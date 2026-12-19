#!/usr/bin/env python3
"""Home-screen news ticker, built from the Telegram channels the owner named.

The channels already read by the channels lane carry news, and he wants it in the ticker
on the launcher's home screen. The file is served next to match_center.json. The
old rule that a served file carries no source name is withdrawn for this file. Every item names its channel
and carries the post's own url, because the file is the record and a headline with no origin cannot be
traced later. None of it is drawn beside a headline: the app prints the ticker line only, and the source
list is read once inside settings.

Rules the file obeys:
  * nothing older than 24 hours in the file, and max_age_minutes states the shorter window the screen shows;
  * one line per item, Arabic, in the post's own words, never cut for length;
  * no duplicate: the same headline twice, in one channel or across channels, is one item;
  * sport only - a post that names no sport is not news for this ticker;
  * every item carries source and url; a bilingual post is shown in its Arabic, never in its English half;
  * no teaser lead: the line says what happened, not "watch the video";
  * a promo, a name card, a bare link or a follow-us line is not news and never enters the set.

Second layer: the file was 100% Telegram, so Telegram alone held the screen up.
It now also reads the sport RSS feeds of the outlets the owner named - the Egyptian desk first, then the
Arabic world desks - and a feed that fails is a failed source in the log, never an empty strip. The
non-Arabic desks (Sky, kicker, Football Italia) are read and logged as corroboration and never printed:
nothing Latin enters this file, and their rows belong to the untranslated queue instead. A source that fails
a run does not take its headlines off the screen: the items it published before stay, carried forward from
the file already published, until a live source brings something newer.

Usage: build_news_ticker.py [--write] [--now ISO] [--dump]
"""
import datetime as dt
import difflib
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
from feed_stamp import code_sha  # noqa: E402  (one definition of which code wrote a file)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ar_text as ar  # noqa: E402  the one Arabic fold
from net_url import quote_url  # a url that carries text is quoted before it reaches the network
import news_desk_pages as desk_pages  # a desk whose own page lists its articles, read from that page
OUT = os.path.join(ROOT, 'news.json')
REPORT = os.environ.get('NEWS_RUN_REPORT') or '/tmp/news_run_report.json'
LOG = os.path.join(ROOT, 'pipeline', 'news_ticker_log.json')
# The video verdict per post, kept so the same post is never opened twice.
# A live post's verdict comes free from the preview page; this file is what a carried post is judged by
# on the next run, when the preview no longer shows it.
VIDEO_CACHE = os.path.join(ROOT, 'pipeline', 'news_video_cache.json')
CHANNEL_CACHE = os.path.join(ROOT, 'pipeline', 'news_channel_cache.json')
# A lineup picture cannot be read by the build: the CI has no eyes. The build writes the pictures it could not
# read here, with the picture's own address and its sha, and a reader that can see fills `lineup_read.json` back.
# The sha is what proves the read belongs to this picture, and a read that is missing or does not match leaves the
# item `lineup_absent` exactly as it is today - the build never depends on the reader being there.
LINEUP_CANDIDATES = os.path.join(ROOT, 'pipeline', 'lineup_candidates.json')
LINEUP_READS = os.path.join(ROOT, 'pipeline', 'lineup_read.json')
# The read itself is thrown away with the picture today: the file kept the ask (post, address, sha) and the answer
# (the lineup), and nothing in between. A matching rule that changes cannot be measured against the pictures it
# failed on when the strings it failed on no longer exist. This file keeps the strings - what the readers produced,
# the names they mapped, and the sha of the picture they came off - so a fix is measured on real cases instead of
# re-read from scratch. Bounded, newest last, one row per picture sha.
GRAPHIC_READS = os.path.join(ROOT, 'pipeline', 'graphic_reads.json')
GRAPHIC_READS_KEEP = 200
LINEUP_READ_MAX = 5           # a build asks for at most this many pictures to be read, and only lineup captions
# A picture whose own words say it is a guess or a composite is never published as a lineup, whatever the read
# says. Measured 2026-12-09: one of the two lineup_absent items was a WhoScored "COMBINED XI" of two clubs with
# ratings beside every name - publishing that as a team sheet would be a fabricated team, not a missing one.
LINEUP_REJECT = re.compile(r'combined\s*xi|ratings|predicted|possible\s*xi|(?:ال)?تشكيل\s*(?:ال)?متوقع|(?:ال)?تشكيلة\s*(?:ال)?متوقعة',
                           re.IGNORECASE)


def lineup_reads(path=None):
    """The reads a seeing reader left behind, keyed by post path, or {} when there are none."""
    try:
        with open(path or LINEUP_READS, encoding='utf-8') as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def lineup_from_read(read, names_ar=None):
    """(names, team) from one read, or (None, reason) when the read cannot be published.

    Three refusals, and each of them is a defect seen in a real picture: a read that covers two teams, a read
    that is not eleven names, and a read where one shirt number appears twice in the same team.
    """
    if not isinstance(read, dict):
        return None, 'the read is not an object'
    # A reader that looked and saw something other than a team sheet says so itself, and the build records the
    # reader's own words on the item instead of turning a composite into a team.
    if read.get('rejected'):
        return None, str(read['rejected'])[:200]
    if read.get('image_sha') and read.get('expected_sha') and read['image_sha'] != read['expected_sha']:
        return None, 'the read was made on another picture'
    teams = read.get('teams') or []
    if len(teams) != 1:
        return None, 'the read carries %d teams' % len(teams)
    team = teams[0] if isinstance(teams[0], dict) else {}
    players = [p for p in (team.get('players') or []) if isinstance(p, dict)]
    names = [str(p.get('name') or '').strip() for p in players]
    names = [n for n in names if n]
    if len(names) != GRAPHIC_XI:
        return None, 'the read has %d names, not %d' % (len(names), GRAPHIC_XI)
    numbers = [str(p.get('number')).strip() for p in players if p.get('number') not in (None, '')]
    if len(numbers) != len(set(numbers)):
        return None, 'the same shirt number appears twice in one team'
    return [player_ar(n, names_ar or {}) for n in names], team.get('name')


def graphic_reads_append(row, path=None, keep=None):
    """Keep one picture's read: the strings, the names they mapped to, and the sha of the picture.

    A read that is not kept cannot be re-measured: the picture is deleted with the workdir, so the only way to ask
    "would the new rule have matched this one" is to have written down what the old rule was given.
    """
    path = path or GRAPHIC_READS
    keep = GRAPHIC_READS_KEEP if keep is None else keep
    try:
        with open(path, encoding='utf-8') as fh:
            doc = json.load(fh)
        rows = doc.get('reads') if isinstance(doc, dict) else None
        rows = [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []
    except (OSError, ValueError):
        rows = []
    sha = (row or {}).get('image_sha')
    if sha:
        rows = [r for r in rows if r.get('image_sha') != sha]
    rows.append(row or {})
    rows = rows[-keep:]
    try:
        d = os.path.dirname(path)
        if d and not os.path.isdir(d):
            os.makedirs(d)
        with open(path, 'w', encoding='utf-8') as fh:
            json.dump({'schema': 1,
                       'note': ('What each attempted lineup picture was read as: the strings the readers produced, '
                                'the names they mapped, and the sha of the picture. `latin_players` is the numbered '
                                'Latin reader alone and is not the outcome; rows written before 2026-12-10 carry '
                                'the same number under `players`. Bounded to the newest %d.' % keep),
                       'reads': rows}, fh, ensure_ascii=False, indent=1)
            fh.write('\n')
    except OSError:
        pass


def lineup_candidates_from(cands, limit=None):
    """The rows a seeing reader needs: post path, the picture's own address, and its sha."""
    rows, budget = [], LINEUP_READ_MAX if limit is None else limit
    for cand in cands or []:
        if len(rows) >= budget:
            break
        it = cand.get('item') or {}
        if it.get('lineup_ar') or not it.get('lineup_absent'):
            continue
        if LINEUP_REJECT.search(cand.get('text') or ''):
            continue
        url = post_image_url(get('https://t.me/%s?embed=1' % cand.get('post')))
        if not url:
            continue
        try:
            blob = get_bytes(url)
        except Exception:  # noqa: BLE001 - a picture that will not download is one fewer candidate, not a fault
            continue
        rows.append({'post': cand.get('post'), 'image': url, 'image_sha': hashlib.sha256(blob).hexdigest(),
                     'title': it.get('title_ar'), 'text': (cand.get('text') or '')[:400]})
    return rows
# The build runs every couple of minutes because the same run feeds the live score, and most channels post a few
# times a day: re-reading them every build buys nothing, spends a request and risks a rate limit. A channel that
# published inside CHANNEL_ACTIVE_MINUTES is read on every build - the cache exists to stop re-reading the quiet
# ones, never to delay a channel that is publishing - and the rest stand on their last read for this long.
CHANNEL_CACHE_MINUTES = 12
CHANNEL_ACTIVE_MINUTES = 60
VIDEO_CACHE_MAX = 4000
# Bylines and outlets these channels actually use, built from their own posts.
# An exact match strips the head; anything else keeps its pipe. A rule cannot tell "جون كروس |" from
# "ريال مدريد | يفوز على إشبيلية", and dropping the first would cut the subject off the second.
BYLINES_PATH = os.path.join(ROOT, 'data', 'news_bylines.json')


def load_bylines(path=None):
    """The exact-match set. A missing or broken file means no list, never a crash and never a guess."""
    try:
        with open(path or BYLINES_PATH, encoding='utf-8') as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return frozenset()
    keys = set()
    for row in doc.get('bylines') or []:
        key = ' '.join((row.get('key') or '').split())
        if key:
            keys.add(key)
    return frozenset(keys)


BYLINES = load_bylines()

# The owner's channel list (2026-12-07): the eight the channels lane already reads, plus the news channels
# he sent for the ticker. A channel that does not resolve is a failed source in the log, never an empty one.
# The channels stay. The owner read the served file and refused the video, not
# the channels - "يعم لا قنوات تليجرام فيها اخبار نصيه، شيل اي حاجه فيها فيديو" - so nothing here is judged by
# its source. A channel that posts a goal clip at 21:03 and a transfer line at 21:07 keeps the transfer line.
# The video test is per post, from the markup the preview page already carries (post_has_video), and the
# title patterns in clip_reason are the second line for the desks that carry no embed at all.
CHANNELS = ['OWSR_3', 'magicoo3', 'matches_today2', 'infosat44',
            'AlwanSports', 'sport_news_6', 'Offsideahdaff',
            'RealMadRIdArabic18', 'RealMadridWorldHD', 'RealMadridNewsHD', 'ReallMadridNews',
            'Madrid50k', 'Akhbar_Alkora', 'mercato077', 'Milan_Arabic', 'Arsenal_Arabic_Channel',
            'Ahly_News72', 'PSG_Arabic_3', 'GOOL53', 'd_s29',
            'ml3bcom1',
            # 2026-12-13 (owner via parent 01:37): the goal channels carry news as well as goals, so they are read
            # here as news desks with the same reader. magicoo3 and Offsideahdaff were already on the list; the
            # rest are added once and measured - a channel that does not answer is recorded in
            # CHANNELS_UNREADABLE with its state and stays out of the read total, never counted as a desk that
            # answered and brought nothing.
            'MEDIAYSMSPORTS1',
            'FASTERGOALEGYY',
            'fastergoal30',
            'live134e',
            'OffsideOffside1',
            'Koortk_Goals',
            'SPLHD0',
            'CounterAttackGoals',
            'Gool_match1',
            'FCBALARABI',
            # measured 2026-12-09 16:54Z, one GET on t.me/s/AlNassr: 13 posts on the preview, 5 inside 24h, 10
            # with real text, 11 of 13 headlines Arabic, newest 15:59Z. Twenty candidate names were tried; this
            # is the only one that carried posts at all.
            # 2026-12-09 19:01Z, the same page again with the build's own filters: 11 headlines, 11 of them new
            # after dedupe (0 duplicates), but only 9 pass the short-title and clip filters and most of those 9
            # are club promotion ("السابعة مساء الغد.. نلتقي") rather than news. A desk is worth what it adds,
            # not what it posts: read this number again before treating the channel as coverage.
            'AlNassr',
            # Measured 2026-12-10 11:19Z, one GET on t.me/s/mbar181: 12 posts on the page, 1 inside 24h, 123
            # subscribers, newest 07:46Z. It is a daily fixtures-and-channels table ("مباريات اليوم والقنوات
            # الناقلة، توقيت مكة المكرمة") and that is a real line for the strip, but one post a day means one
            # line a day: the channel is coverage of the schedule, not a feed of news.
            'mbar181']

# A channel that cannot yield a post is not a channel that was read, and sitting in the
# list it propped up a 26/26 that was never true - the counter asked "did the page answer", never "did it carry
# anything". Measured 2026-12-09 01:50 EET, one GET per name:
#   matches_today2317260  t.me/<name> answers the contact page with no subscriber count: the username is gone.
# A closed preview and a gone username are two different facts and they used to share this list. The username
# is gone for everyone; the preview is off, which is a door the channel can open again, and a channel sitting
# outside the list reads as "nobody looked" - the opposite of what was measured. So the two preview-off channels
# moved to CHANNELS_UNREADABLE below, where they are still declared, still measured, and never counted as read.
# The name, the date and the reason stay here so the removal is a record instead of a quiet deletion.
# A channel that has gone quiet is paused, not deleted. It is not fetched, the date and the
# measurement stay here, and putting its name back in CHANNELS is the whole of bringing it back. These channels post
# around matches like the rest, so silence is a reason to stop spending a request on them, not a verdict.
# The pause is no longer a list a person edits: a channel quiet for CHANNEL_PAUSE_HOURS is paused by the clock
# and comes back by itself on its first new post. The one entry that used to live here is kept as a record.
# Owner 2026-12-10 (parent): the channels measured and closed in telegram_channels_status.NOT_FETCHED are not
# fetched here either - one registry, so a channel cannot be paused in one lane and read in another.
try:  # noqa: SIM105
    import telegram_channels_status as _tcs
    _NOT_FETCHED = _tcs.NOT_FETCHED
except Exception:  # noqa: BLE001
    _NOT_FETCHED = {}
CHANNELS = [c for c in CHANNELS if c not in _NOT_FETCHED]
CHANNELS_PAUSED_RECORD = [
    {'name': 'ZTT9I', 'decided': '2026-12-09',
     'reason': 'last post 2026-12-03T20:12Z, 5 days of silence at the measurement (2026-12-09 11:12Z)'},
]
CHANNELS_REMOVED = [
    {'name': 'matches_today2317260', 'decided': '2026-12-09',
     'reason': 'username gone: t.me/matches_today2317260 answers the contact page with no subscriber count'},
]
# Declared, measured, and closed: t.me/s/<name> answers 302 to the channel page, so the public page carries the
# name, the subscriber count and the description, and not one post. These are not failures - nothing is broken
# and retrying buys nothing - and they are not silent channels either. They are in the list with a state, so
# "closed" reads differently from "never asked about", and they are never counted in the read total.
# Measured again 2026-12-10 11:15Z, one GET each: Satellite2024 12,090 subscribers, alnaassrr 28,269, both 302.
CHANNELS_UNREADABLE = [
    {'name': 'Satellite2024', 'status': 'unreadable', 'decided': '2026-12-09',
     'measured': '2026-12-10T11:15:00Z', 'subs': 12090, 'title': 'ستلايت قنوات رياضية مجانية',
     'reason': 'preview off: t.me/s/Satellite2024 answers 302, so the public page carries no post'},
    {'name': 'alnaassrr', 'status': 'unreadable', 'decided': '2026-12-09',
     'measured': '2026-12-10T11:15:00Z', 'subs': 28269, 'title': 'قناة أخبار النصر السعودي',
     'reason': 'preview off: t.me/s/alnaassrr answers 302, so the public page carries no post'},
]
# Readable and not news. Measured 2026-12-10 11:15Z: MTVLauncher posted 2 items in a day, both launcher release
# notes ("MTV Launcher v1.4.34"); ZTT9I posted 7 and 7 of them were score fragments ("1-0 مدريد", "هدف
# اوديغارد") that are a scoreboard tick, not a line. Both were read and dropped by the filters anyway - the list
# says why, so the next person does not spend a request finding out again.
CHANNELS_EXCLUDED = [
    {'name': 'MTVLauncher', 'decided': '2026-12-10',
     'reason': 'not news: launcher release notes (2 posts in 24h at the measurement)'},
    {'name': 'ZTT9I', 'decided': '2026-12-10',
     'reason': 'score fragments, not lines: 7 of 7 posts in 24h were "1-0 مدريد" / "هدف اوديغارد"'},
]
# Containers, not channels: a folder link lists chats and an invite link joins one, and both need a Telegram
# account to read. Recorded so the list is complete and the reason is written down; never fetched, never joined.
# Measured 2026-12-10 11:16Z: the two addlist pages carry the folder name and a "View Chats" button with zero
# channel names on them, and the invite link carries the channel name, 12,022 subscribers and zero posts.
CHANNELS_REQUIRES_MEMBERSHIP = [
    {'kind': 'folder', 'name': 'Gool ⚽', 'url': 'https://t.me/addlist/6x9PCSyHXEM3YmI0',
     'status': 'requires_membership', 'measured': '2026-12-10T11:16:00Z'},
    {'kind': 'folder', 'name': 'News ⏲️', 'url': 'https://t.me/addlist/3JTDvXiSU1o4YjQ0',
     'status': 'requires_membership', 'measured': '2026-12-10T11:16:00Z'},
    {'kind': 'invite', 'name': 'غول بلس - اهداف - مقاطع 🎥⚽️', 'url': 'https://t.me/+HNR1NBB2Jjs5MzMy',
     'status': 'requires_membership', 'measured': '2026-12-10T11:16:00Z'},
]
# X is read as a profile, over one plain GET, with no login and no browser session. Measured 2026-12-10 11:16Z on
# sixteen handles: fifteen answer 200 and the page carries the posts themselves in its own JSON - `full_text` for
# the words, `created_at_ms` for the time - so the desk is readable without anyone's account. Goal_X2 answered
# 404 (the handle does not exist) and is not a source at all.
# The caveat travels with every number read from here: a profile page renders six or seven posts and no more, so
# a count taken off it is the window's ceiling, not the account's output. Polling every cycle keeps that window
# ahead of the posts; "how many did it post today" cannot be answered from here.
X_HANDLES = ['mi2040mim', 'mj_aldamkhi', 'TOSPORTHD', 'kuwaity__10', 'euroAS2020', 'Fotball_Today',
             'ASK_JEDDAH2018', '7ASRI_SPORTS', 'MOCODE11', 'eisa_news', 'Saad_iQ7', 'Siiros2',
             'SfrSport_', 'Khzammm', 'ml3b_football']
# x.com answers the read-only bot agent with a shell that carries no post; the profile's own JSON is served to a
# browser agent. The header is the whole difference, and it is one GET per handle per build, cached like a channel.
X_UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) '
        'Chrome/122.0.0.0 Safari/537.36')
# Measured 2026-12-10 11:45:13Z, the first build that ran the X read: all fifteen profiles answered
# `HTTPError: HTTP Error 403: Forbidden` in the same build, and the same GET with the same headers answered 200
# with the whole page from outside GitHub a few minutes later. A refusal that arrives on every profile at once is
# one fact about the address the build runs from, not fifteen facts about fifteen accounts, so it is recorded
# once - with this reason, its first and last sighting and the attempts it has cost - instead of fifteen bare
# failures with no date and no count.
X_BLOCK_REASON = ('403 from the build runner: the same GET answers 200 from outside GitHub, '
                  'so the profile page and the header are not what is refused')
# A blocked family is asked again once every X_EVERY_BUILDS builds, and at least once every X_EVERY_HOURS of wall
# clock. The build count alone is never if the workflow itself stops, which is exactly when a block would lift
# unnoticed: six builds is ~14 minutes at the measured 2.3-minute cadence, six hours is the longest a closed door
# goes unchecked.
X_EVERY_BUILDS = 6
X_EVERY_HOURS = 6
# the two answers that are about the address rather than about the handle: a block and a rate limit. A 404 is a
# handle that does not exist and belongs to that one row, never to the family.
X_REFUSAL_CODES = ('403', '429')
# A source we have decided we cannot read is not a failure, and counting it as one leaves `degraded` true for ever -
# a permanent warning is not a warning. Measured 2026-12-10 11:45Z: fifteen X profiles answered 403 from this runner
# while the same GET answered 200 from outside GitHub, and there is no route that is not a login or a bypass. The
# family is named once here, so the served file, the status file and the report cannot disagree about it.
X_NOT_CARRIED_WHY = ('x.com refuses this runner; the public syndication endpoint answers 429 with no post, '
                     'so no route without a login')
# The worker reads the same fifteen profiles and this build reads the worker's file. Measured 2026-12-11 15:52Z: the
# same GET on x.com/Fotball_Today answers 403 from the build runner and 200 with 166,649 bytes from a host that is not
# GitHub, and that page carries the posts `parse_x_profile` splits on - five rows, one of them from 2026-12-07. So the
# read moves to the one address that is not refused, and the parser does not move with it: the wire carries the page,
# not a second reading of it, so one parser answers for both roads.
X_WIRE_URL = 'https://madrid-live.mostafahassan1582000.workers.dev/x_wire.json'
X_WIRE_STATUS_URL = 'https://madrid-live.mostafahassan1582000.workers.dev/x_wire_status.json'
# A wire older than this is the last read and not this one. The age travels into the row with it, because a build that
# read a twenty-minute-old page and called the accounts read is the same defect as a field named ok over a dark desk.
X_WIRE_MAX_AGE_MINUTES = 20
# A strip line needs words. Measured 2026-12-10 11:15Z on the owner's own channel list: 35 of 252 posts in a day
# carried fewer than twenty Arabic letters - "🇫🇷", "👀🔥", "💎" - and each one that shipped was a line with
# nothing on it. Twenty is the floor, and a post under it is counted under its own name so the number is
# readable every build instead of the drop disappearing into "too short".
MIN_ARABIC_LETTERS = 20
UA = 'Mozilla/5.0 (compatible; madrid-live-bot; read-only, one GET per page)'
RSS_UA = 'Mozilla/5.0 (compatible; madrid-live-bot; read-only, one GET per feed)'

# The second layer, and its priority is the order of this list. Every url here was
# fetched live on 2026-12-07 and returned 200 with dated items; a url that stops answering is a failed source
# in the log and never a silent gap. Marca is deliberately absent: its feed's newest item was 4 December, and a
# dead feed in a fallback list is worse than no fallback, because it reads as cover that will never fire.
#   publish=False: the desk is not Arabic. It is still read, still logged, and still corroborates a story, but
#   nothing Latin enters news.json - the English queue is where untranslated rows live.
FEEDS = [
    {'name': 'youm7_sport', 'name_ar': 'اليوم السابع - الرياضة',
     'url': 'https://www.youm7.com/rss/SectionRss?SectionID=298', 'lang': 'ar', 'publish': True,
     'cache_bust': True, 'strip_prefix': r'^\s*المصدر\s*:\s*اليوم السابع\s*'},
    # 2026-12-10 12:30Z: measured on the live site, not assumed - the section page answers 200 (228668 bytes),
    # the feed carries 10 items when it is fetched through this builder's own quote_url (8837 bytes, so the
    # percent-encoded slug survives), and an article page taken from that feed answers 200 (266891 bytes) with
    # `class="article-body-wrap"` holding 16 paragraphs and 4872 characters of Arabic. An Egyptian desk with a
    # working feed and a readable article page is what the 403 desks could not give.
    # 2026-12-11: this desk is refused at the door we knock on - not failing, and not a decision. Measured: the
    # address below, percent-encoded exactly as it is written, with this build's own User-Agent and FEED_HEADERS,
    # answers 200 with a valid feed from outside the runner and 403 from inside it, so the block is on the runner's
    # egress and not on the request. That is an event that happened to us, so it is counted as a failure in the
    # status file - `sources_failed`, with the 403 in its reason - and never as "we decided not to carry it":
    # not_carried is a choice, and a choice is not something that lifts when the egress does.
    # The backup road, measured 2026-12-11 11:10Z from outside the runner: Bing News RSS for the desk
    # (`format=RSS`) answers 200 with 12 rows, every one dated and Arabic, and it is a different host, so a blocked
    # egress becomes a failover instead of a gap. Its rows link through a tracker
    # (`bing.com/news/apiclick.aspx?...&url=<the publisher's own page>`) and `link_param` takes the publisher's own
    # address out of that query, so a line published from the backup still points at masrawy, not at a redirect.
    # Its index for this desk is not fresh, and that is measured rather than assumed: at 11:12Z the newest row it
    # carried was 02:44Z, eight hours behind, so on a build with a 240-minute window the backup keeps the desk
    # declared and read and still publishes nothing. It is a road, not a substitute for the primary - which is why
    # a desk that was refused at its own address stays counted as failed even when the backup answered.
    {'name': 'masrawy', 'name_ar': 'مصراوي - الرياضة',
     'url': 'https://www.masrawy.com/rss/feed/27/%D8%B1%D9%8A%D8%A7%D8%B6%D8%A9', 'lang': 'ar', 'publish': True,
     'host': 'masrawy.com',
     'alternates': [{'url': ('https://www.bing.com/news/search?q=site%3Amasrawy.com%20'
                             '%D8%B1%D9%8A%D8%A7%D8%B6%D8%A9&format=RSS&setlang=ar'),
                     'link_param': 'url', 'filter_sport': True}]},
    # Three Egyptian desks from the owner's own list that had no feed here. Each is
    # the site's Google
    # News mirror, filtered to the host that answered (measured live: 100 rows each, every row from the site
    # itself), and filter_sport is on because these desks publish politics and gold prices beside the football:
    # only a row that names the sport enters the ticker.
    # 2026-12-10: the section page is the road. Its own probe answered 200 from the lane's network at 06:16:25Z
    # (the sitemap's 200 said nothing about it), and the page a plain GET returns carries 12 rows that each pair a
    # publish time with a link, newest first. The Google mirror answered 30 rows and all 30 were
    # news.google.com/rss/articles, so the desk kept none and published nothing while it read as a quiet desk.
    # Measured 06:18Z: 82 article links on the page and only the `div.time-title` blocks carry a time - the
    # picture blocks are not rows, and a block with no time is dropped rather than given the build's clock.
    {'name': 'almasryalyoum', 'name_ar': 'المصري اليوم - رياضة', 'page_kind': 'almasryalyoum',
     'url': 'https://www.almasryalyoum.com/section/index/8',
     'lang': 'ar', 'publish': True, 'host': 'almasryalyoum.com',
     'filter_sport': True},
    # 2026-12-10: the site serves its own sport feed and it is read instead of the mirror. Measured at 05:24Z:
    # https://www.shorouknews.com/sports/rss answers 200 application/rss+xml with 9 rows, every one carrying a
    # pubDate, 9 of 9 passing the strict sport filter, and not one link on news.google.com. The mirror this
    # replaces answered 30 rows and all 30 were news.google.com/rss/articles, so the desk kept none and published
    # nothing while it read as a quiet desk. The site's own pages are no road: /sports answers 200 with article
    # links that carry a date and no time of day, and sitemap.xml is 500 <loc>s of 2012-era view.aspx pages and
    # section links. filter_sport stays on: the feed is the sport section, and a row that does not name the sport
    # still does not belong on the strip.
    {'name': 'shorouknews', 'name_ar': 'الشروق - رياضة',
     'url': 'https://www.shorouknews.com/sports/rss',
     'lang': 'ar', 'publish': True, 'host': 'shorouknews.com', 'strip_suffix': True,
     'filter_sport': True},
    {'name': 'elwatannews', 'name_ar': 'الوطن - رياضة',
     # This desk read the newspaper's front page, a site: query with no sport
     # section, and answered with thirty general rows every cycle - the fast train, a corruption committee, a
     # horoscope - all of them correctly dropped by the strict sport filter, so it published nothing and its
     # last line on the strip left at 03:46Z. The site serves no RSS of its own (/rss and /rss/sport are 404),
     # so the query names the sport instead: measured at 02:40Z, thirty rows and four that pass the strict
     # filter and the clips. The query below is percent-encoded because its words are Arabic:
     #   site:elwatannews.com (الدوري OR مباراة OR كرة القدم OR الأهلي OR الزمالك)
     'url': ('https://news.google.com/rss/search?q=site%3Aelwatannews.com%20'
             '%28%D8%A7%D9%84%D8%AF%D9%88%D8%B1%D9%8A%20OR%20%D9%85%D8%A8%D8%A7%D8%B1%D8%A7%D8%A9%20OR%20%D9%83%D8%B1%D8%A9%20%D8%A7%D9%84%D9%82%D8%AF%D9%85%20OR%20%D8%A7%D9%84%D8%A3%D9%87%D9%84%D9%8A%20OR%20%D8%A7%D9%84%D8%B2%D9%85%D8%A7%D9%84%D9%83%29'
             '&hl=ar&gl=EG&ceid=EG:ar'),
     # The publisher's own list first, the mirror only when it carries nothing.
     'list_url': 'https://www.elwatannews.com/news-sitemap.xml',
     'lang': 'ar', 'publish': True, 'host': 'elwatannews.com', 'strip_suffix': True,
     'filter_sport': True},
    {'name': 'yallakora', 'name_ar': 'يلا كورة',
     'url': 'https://news.google.com/rss/search?q=site:yallakora.com&hl=ar&gl=EG&ceid=EG:ar',
     'list_url': 'https://www.yallakora.com/feed/sitemap?type=egyptnews&count=200&page=1',
     # its list carries Cairo wall-clock time labelled +00:00 (see parse_publisher_list)
     'list_local_offset_hours': 2,
     'lang': 'ar', 'publish': True, 'host': 'yallakora.com', 'strip_suffix': True},
    # 2026-12-10: the front page is the live list and the mirror is no road at all - measured 05:24Z, the
    # mirror answered 30 rows and all 30 were news.google.com/rss/articles, so the desk kept none and published
    # nothing. Its sitemap is not a road either: every section ends at 2025-12-30 while the front page carried
    # article 543777 from that morning. The reader opens the articles the page lists, up to MAX_ARTICLES, and
    # takes each row's time from the article's own datePublished - measured the same minute, 27 links on the page
    # and 12 articles inside the build window. A row whose page carries no datePublished is left out, not guessed.
    {'name': 'filgoal', 'name_ar': 'في الجول', 'page_kind': 'filgoal',
     'url': 'https://www.filgoal.com/',
     'lang': 'ar', 'publish': True, 'host': 'filgoal.com'},
    {'name': 'kooora', 'name_ar': 'كووورة',
     'url': 'https://news.google.com/rss/search?q=site:kooora.com&hl=ar&gl=EG&ceid=EG:ar',
     'list_url': 'https://www.kooora.com/sitemap/google-news.xml',
     'lang': 'ar', 'publish': True, 'host': 'kooora.com', 'strip_suffix': True},
    # Added on the owner's decision, from a measured read rather than from a guess.
    # بطولات is a football desk end to end, so `filter_sport` stays off: there is nothing on it for the strict
    # test to remove, and switching it on would only drop real football whose title names no sport word.
    # Measured 2026-12-09 04:15Z on site:btolat.com: 100 rows, every one carrying
    # <source url="https://www.btolat.com">, 90 of them naming a sport term, 21 inside the 360-minute display
    # window, newest 23:23Z ("تشكيل ريال مدريد المتوقع أمام آرسنال اليوم في دوري أبطال أوروبا"). Every title
    # ends with " - بطولات", so strip_suffix takes the outlet off and nothing else. The site's own /rss answers
    # 403, so the mirror is the only road - the same road the other publishing desks use.
    {'name': 'btolat', 'name_ar': 'بطولات',
     'url': 'https://news.google.com/rss/search?q=site:btolat.com&hl=ar&gl=EG&ceid=EG:ar',
     # The mirror was the only address this desk had, and every mirror row is a Google link that cannot be opened
     # or dated, so the desk published nothing build after build while its row read ok. The publisher serves a news
     # sitemap with the article's own publish time: measured 2026-12-09 22:46Z, 100 rows, 100 carrying
     # news:publication_date, 19 of them inside the 120-minute window and the newest one a minute old. That is a
     # real list, so the desk reads its publisher first and keeps the mirror as the fallback it already was.
     'list_url': 'https://www.btolat.com/sitemap/xmlnews',
     'lang': 'ar', 'publish': True, 'host': 'btolat.com', 'strip_suffix': True},
    {'name': 'alarabiya_sport', 'name_ar': 'العربية - رياضة',
     'url': 'https://news.google.com/rss/search?q=site:alarabiya.net/sport&hl=ar&gl=EG&ceid=EG:ar',
     'lang': 'ar', 'publish': True, 'host': 'alarabiya.net', 'strip_suffix': True},
    # BBC Arabic's "sport" feed is not a sport feed. Measured live: 23 items and
    # the first one was "إيران تعلن احتراق أربع ناقلات نفط في هرمز" - the address serves the general Arabic
    # feed. With filter_sport on it published nothing, run after run, while source_health said ok:true, which
    # is a source that lies. It is out; the four desks below take its place, each measured live today.
    # الجزيرة رياضة. https://www.aljazeera.net/rss/sport is NOT a sport feed - measured
    # live, its channel title is «الجزيرة نت» and its 25 rows were the dollar and AI, Ukrainian wheat, a US
    # carrier and the Iraqi PM on displaced people. That path soft-404s into the front page, the same fault as
    # bbc_arabic_sport. The Google News mirror of the /sport section was measured instead: 100 rows, every one
    # of them sport, with «شاهد» and «(فيديو)» items in it, which is what the desk should have been reading.
    # Re-check this address in a week: a soft-404 is how the last one died.
    # The desk reads the feed the site declares on its own homepage
    # (<link rel="alternate" type="application/rss+xml">), not its sitemap and not the Google mirror. The sitemap
    # stays closed by robots.txt (below), and the mirror's newest row was 2026-12-09T20:00:00Z at 03:58Z while the
    # desk kept publishing through the night. Measured 2026-12-10 06:05Z: /rss answers 301 to the site's own feed
    # id, and the feed answers 200 application/rss+xml with 25 items, 7 of them tagged رياضة, every one carrying a
    # real pubDate. The address kept here is /rss rather than the id it redirects to, so a rotated id is followed
    # instead of breaking the desk.
    # This is the whole site's feed, so the item's own tag decides what is sport: `sport_category` keeps the rows
    # tagged رياضة and drops the rest, including a row carrying no tag. Measured on the same feed: أخبار 10,
    # سياسة 3, رياضة 7, اقتصاد 2, and one each of صحة, علوم, تكنولوجيا. A word test on this feed would call a
    # politics story about a football federation sport and miss a sport story whose headline carries no word.
    {'name': 'aljazeera_sport', 'name_ar': 'الجزيرة - رياضة',
     'url': 'https://www.aljazeera.net/rss',
     'sport_category': 'رياضة',
     'list_url': 'https://www.aljazeera.net/news-sitemap.xml',
     # This desk is read through the mirror only, and its own sitemap is not read for
     # news, for article bodies, or by the reachability probe. The reason is aljazeera.net's robots.txt, which
     # names AI crawlers (ClaudeBot, anthropic-ai, GPTBot, ChatGPT-User, PerplexityBot, cohere-ai, Bytespider) with
     # `Disallow: /`. We are another user agent and not blocked technically, but a sitemap read is a crawl whether it
     # asks for a headline or a body, and the owner's rule is no source whose terms keep this use out. The list
     # address stays on the desk so the road exists if the site's policy changes: set both flags back.
     'list_news': False, 'body_match': False,
     'lang': 'ar', 'publish': True, 'host': 'aljazeera.net', 'strip_suffix': True,
     # sport_desk keeps the word test off rows the tag has already decided: the tag is the gate here, and the
     # keyword filter on top of it would drop a tagged sport row whose headline carries none of the words.
     'filter_sport': True, 'sport_desk': True},
    # The desk stays in FEEDS as stale, not deleted, and the UA below is deliberate.
    # Measured 2026-12-08 06:28Z from one address, one second, 8 UA values on the same URL:
    #   no UA / Python-urllib/3.11 / curl/8.5.0  -> 200, 157,842 bytes, 27 dated rows
    #   Chrome 131 full, Chrome without a version, Firefox 133, Googlebot, madrid-launcher/1 -> 403
    # Akamai on the origin refuses browser UAs and accepts non-browser ones (the 403s carry
    # akamai-cache-status: "Error from child"). So do not "fix" this by looking like a browser: that is the one
    # change measured to break it. The runner's own failure is a 301 redirect loop that does not reproduce from
    # this address with the same default UA, so the remaining variable is the runner's egress country (this
    # address reports country-code: US). Open question for whoever can run it inside Actions.
    # Content: newest item on the wire 2026-12-07T21:46:23Z and zero items inside the 6h display window, so the
    # desk contributes nothing today. That is why its row reads stale, not ok and not failed.
    # العربي الجديد - رياضة: removed 2026-12-10 It refuses us at the door: 403 Access Denied (Akamai) on
    # /rss/sport and /rss and /feed and /sport/rss, a 301 redirect loop on the runner, robots.txt with no AI rule
    # to read, news-sitemap 404, and a sitemap frozen at 2024-05-23. A source that answers 403 on every path is
    # not a source, and its row was the one line in `feeds_failed` every build while it never fetched anything.
    # The record lives in DESKS_REMOVED with the address; one entry in this list puts it back if the site opens.
    # الشرق الأوسط: its sport-section feed is stale (newest 26 November), the paper's own feed is live, so the
    # paper is read whole and only a row that names the sport is published.
    # 2026-12-12 (owner): this address is the whole paper's feed, not a sport desk, and the word filter let four
    # world-news items through under a channel named sport. The feed tags every item, so the tag decides: sport is
    # رياضة عالمية or رياضة سعودية and nothing else. A row carrying no tag is not sport, because nothing says it is.
    {'name': 'aawsat_sport', 'name_ar': 'الشرق الأوسط - رياضة',
     'url': 'https://aawsat.com/feed', 'lang': 'ar', 'publish': True, 'filter_sport': True,
     'sport_category': ('رياضة عالمية', 'رياضة سعودية')},
    # المنتخب المغربي - 30 rows, dated within the hour.
    {'name': 'almountakhab', 'name_ar': 'المنتخب - رياضة',
     # /rss answers a 266-byte HTML meta-refresh page pointing at /feed. It resolves
     # today, which is why it is wrong: a redirect standing in for a feed stops working without anyone noticing,
     # and the desk then reads as quiet. /feed serves 30 items, newest measured at 22:11Z.
     'url': 'https://www.almountakhab.com/feed', 'lang': 'ar', 'publish': True},
    {'name': 'sky_sports', 'name_ar': 'سكاي سبورتس',
     'url': 'https://www.skysports.com/rss/12040', 'lang': 'en', 'publish': False},
    {'name': 'kicker', 'name_ar': 'كيكر',
     'url': 'https://newsfeed.kicker.de/news/aktuell', 'lang': 'de', 'publish': False},
    {'name': 'football_italia', 'name_ar': 'فوتبول إيطاليا',
     'url': 'https://www.football-italia.net/feed', 'lang': 'en', 'publish': False},
]
# The sources we decided not to use, written here by hand, each with its reason. A
# source never enters this list because it failed. It stays declared and it stays failed, because a denominator that
# shrinks with the failures is a report that always agrees with itself: measured 11:45Z, alaraby_sport moved
# failed -> redirect -> refused in two hours and took `feeds.read` from 14 to 11 of 15 with `failed: 0` and
# `ok: true` in the same block. Only a line here takes a source out of the denominator.
OFF_BY_DESIGN = (
    ('sky_sports', 'English desk: read for corroboration, never published in an Arabic ticker'),
    ('kicker', 'German desk: read for corroboration, never published in an Arabic ticker'),
    ('football_italia', 'Italian desk: read for corroboration, never published in an Arabic ticker'),
)
OFF_BY_DESIGN_NAMES = tuple(n for n, _ in OFF_BY_DESIGN)
# The sources we say we use. Fixed by this list, not by whether a source answered: a desk that refuses access is
# still one of ours, so `read` can fall below `declared` and the gate goes red instead of getting shorter.
DECLARED_FEEDS = tuple(f['name'] for f in FEEDS if f['name'] not in OFF_BY_DESIGN_NAMES)
FEEDS_BY_NAME = {f['name']: f for f in FEEDS}
# A declared source the site refuses is not "off by design" - writing that on the
# sources screen would be a lie - and it is not a failure without an explanation either. It is a KNOWN REFUSAL:
# it stays declared, its reason and the day it was first seen are recorded, it comes out of `failed`, and the
# gate is green because every declared source is accounted for, not because the denominator got shorter. If the
# refusal changes or the desk starts answering, it leaves this list and shows up as a read desk or a failure.
def mark_empty_desks(feed_health, stats):
    """Name every publishable desk that answered and put nothing on the strip.

    This block used to read `name` - a variable left over from the loops above it - so
    every empty desk was explained with the last desk's drop reasons, and a desk the sport filter had emptied said
    "no row inside the window". Measured on the served file at 04:47Z: shorouknews carried
    `dropped_by_reason: {not_sport: 30}` and an error that blamed the clock. It is a function now, so the name it
    explains is its own argument and a test can hold it to that.
    """
    for src in FEEDS:
        h = (feed_health or {}).get(src['name'])
        if not h or not h.get('ok') or not src.get('publish', True):
            continue
        if not h.get('items_display'):
            # not failed: ok stays a statement about the fetch, and a desk that answered but shows nothing is
            # named with both counts instead of turning the gate red every quiet night - a gate that cries wolf
            # daily stops being read. This flag is the health row's own; the served row's `state` is read off
            # the wire by feed_state and does not take it.
            h['stale'] = True
            if not h.get('redirect'):
                h['error'] = empty_row_reason(src['name'], h, stats)
    return feed_health


def empty_row_reason(name, row, stats):
    """Why a desk that answered put nothing on the strip.

    The row said "none inside the 360-minute display window" about every empty desk,
    so a desk a filter had emptied read as a desk the clock had emptied. The two are now told apart: kept items
    that are all older than the display window say so, and a desk the filters emptied names them, with counts.
    """
    reasons = ((stats or {}).get('reasons_by_source') or {}).get(name) or {}
    top = sorted(reasons.items(), key=lambda kv: (-kv[1], kv[0]))[:3]
    why = ', '.join('%d %s' % (n, DROP_LABELS.get(r, r)) for r, n in top)
    kept = row.get('items_kept') or 0
    if kept:
        return ('answered with %d rows, kept %d in %dh, all older than the %d-minute display window%s'
                % (row.get('rows') or 0, kept, WINDOW_H, display_minutes(stats),
                   ('; dropped %s' % why) if why else ''))
    return ('answered with %d rows and kept none in %dh: %s'
            % (row.get('rows') or 0, WINDOW_H,
               ('the filters took them all - %s' % why) if why else 'no row inside the window'))


# The served row names a drop reason in words, not in the counter's key.
DROP_LABELS = {
    'not_sport': 'dropped as not sport',
    'not_news': 'dropped as not news',
    'outside_window': 'older than the 24h window',
    'short_title': 'dropped as too short',
    'watch': 'dropped as a watch/listen listing',
    'listing': 'dropped as a listing',
    'fixture': 'dropped as a fixture row',
    'phase': 'dropped as a phase line',
    'archive': 'dropped as archive',
    'unparseable_date': 'dropped: the date could not be read',
    'video': 'dropped as a video post',
}
REFUSED_KNOWN_STATE = 'refused_known'
# A recorded state is not a permanent home. A desk that answers with nothing is
# `empty` while that is new information, and after this many hours of the same answer it is `stale` - the same
# desk with a longer silence, said out loud, instead of an "empty" that could sit there for a week looking
# recorded. `ok` does not change with the label; the counters do, so the desk is never buried inside "fine".
EMPTY_TO_STALE_HOURS = 6
# How much slower than its own rhythm a source has to be before it counts as stopped. The rhythm is measured from
# the source's own rows (the median gap between its recent posts), never typed in here: a desk that publishes
# every three hours is healthy at eight hours of silence, and a desk that publishes every ten minutes is not.
CADENCE_MARGIN = 3
CADENCE_MIN_ROWS = 3
REFUSED_KNOWN = tuple((f['name'], f.get('reason') or '', f.get('decided') or '', f.get('url') or '')
                      for f in FEEDS if f.get('off_reason') == 'source_refuses_access')
REFUSED_KNOWN_NAMES = tuple(r[0] for r in REFUSED_KNOWN)
REFUSED_KNOWN_REASON = {r[0]: r[1] for r in REFUSED_KNOWN}
# A desk whose rows are read and can never be published: the state is `not_publishable`, and this is the reason
# written down once instead of rediscovered every build. Measured 2026-12-10 11:33Z on alarabiya_sport: 30 rows,
# all 30 Google News mirrors, no `list_url`, and sitemap.xml / ar-news-sitemap.xml / /sport / /ar/sport all 403
# to both the bot and a browser user-agent. The redirect does not decode either: the base64 payload carries no
# URL in any of the 30, the decode endpoint answers error 3, and following the redirect returns to Google and
# then 429. Four read paths, all measured, all closed.
NOT_PUBLISHABLE_REASON = {
    'alarabiya_sport': 'no list_url, mirror-only, 4 read paths 403, redirect decode 0/30',
}
NOT_PUBLISHABLE_AR = 'كل صفوفه مرايا — مقروء ومش بينشر'
REFUSED_KNOWN_SINCE = {r[0]: r[2] for r in REFUSED_KNOWN}
REFUSED_KNOWN_URL = {r[0]: r[3] for r in REFUSED_KNOWN}

# a feed is read for at most this many rows a run: the desks above are mirrors of busy sites, and one of them
# must not fill the ticker while another sits at zero.
FEED_CAP = 30

# A desk taken out of FEEDS is a decision, and a decision with no record is a number
# that quietly improves. `feeds.total` follows this list, so deleting an entry turns 14/15 into 14/14 and a
# reader sees a repair where there was a deletion. Every desk removed from FEEDS is listed here with the date and
# the measured reason, and it is published in the served file.
DESKS_REMOVED = [
    {'name': 'alaraby_sport', 'name_ar': 'العربي الجديد - رياضة',
     'decided': '2026-12-10',
     'reason': 'the site refuses access on every feed path: 403 Access Denied (Akamai) on /rss/sport and /rss and '
               '/feed and /sport/rss, a 301 redirect loop on the runner, robots.txt with no AI rule, news-sitemap '
               '404, and a sitemap frozen at 2024-05-23. The address that refused: '
               'https://www.alaraby.co.uk/rss/sport. One entry in FEEDS puts it back if the site opens.'},
    {'name': 'bbc_arabic_sport', 'name_ar': '\u0628\u064a \u0628\u064a \u0633\u064a \u0639\u0631\u0628\u064a - \u0631\u064a\u0627\u0636\u0629',
     'decided': '2026-12-07',
     'reason': 'the address serves the general Arabic feed, not a sport section: 23 rows and the first was a '
               'story about oil tankers in Hormuz. With filter_sport on it published nothing run after run '
               'while the health block said ok.'},
]
# The cap was the limit, not the sources. Measured live: 232 unique Arabic
# items a day from 19 of 26 channels, one every six minutes. At 40 the file reached 116 minutes
# back; at 120 it reached 135 minutes once the six Arabic RSS desks joined, and it evicted 28 items that
# were still inside the six-hour window. Raise it to 180 and keep the depth -
# the cap bounds a display, it does not decide what counts as news, and a per-source cap is refused
# because it would silence the quiet channels. If 180 still evicts inside the window, the cap rises again;
# the window does not shrink. Measured again at 180: the file reached 260 minutes back and still evicted
# seven items inside the window, because 199 items were inside it at that minute (0.56 items a minute, the
# six desks included). 240 holds the whole six-hour window today with room for a busier hour, and the cap
# stays a volume guard only: the window is enforced by DISPLAY_MINUTES above it.
MAX_ITEMS = 240
# Measured on the served file at 2026-12-09T22:03:06Z: five telegram channels held 147 of the 240 lines (61.3%)
# and one of them held 37, so the strip read as one club's feed with the league somewhere underneath it. A share
# is not a block: a line over its desk's share stands aside for the newest line of another desk and comes back
# when no other desk has one, so the rule distributes the strip and never shortens it.
SOURCE_SHARE = 0.10
WINDOW_H = 24
# The build reads 24 hours back and the screen shows the newest two hours of it. The app reads max_age_minutes
# and drops anything older, so the file must state the display window, not the build window.
# The window is fixed, and it is narrow because speed is the product: the screen sits beside a live score, and
# a four-hour-old headline on it reads as a slow app. Measured on the served file at 14:48Z: 43 of its 240
# lines were inside 60 minutes, 118 inside 120, 189 inside 180. A quiet hour showing 43 lines is a strip that
# scrolls, not a strip that ran out; widening to fill it would trade freshness for length, which is the wrong
# trade on this screen. The ladder below is the one thing that moves it, and only inside DISPLAY_MINUTES_MAX.
DISPLAY_MINUTES = 120
# a guard, not a dial: nothing may raise the window past this without saying so out loud
DISPLAY_MINUTES_MAX = 240
assert DISPLAY_MINUTES <= DISPLAY_MINUTES_MAX
# The freshness window is a floor on freshness, not a licence to show an empty strip. Measured on the served
# history (2026-12-08 14:00Z to 2026-12-09 21:00Z, hourly): the file holds 240 lines all evening and falls to
# 199 at 03:00Z, 76 at 04:00Z and 38 at 06:00Z - so a thin screen is a real hour of the night, not a bad build.
# The ladder only moves when the fresher tier cannot fill the strip, and "fill" is CONTENT_FLOOR_ITEMS - the same
# number the gate uses to decide the strip is not being fed. It is read from there instead of written here:
# measured 2026-12-10 04:07Z, the two disagreed on the same build - the ladder stopped at the first tier holding
# five lines and called the strip filled while the gate called those five lines empty - and a strip cannot be both.
# 2026-12-10: the ladder stops at the guard. Measured 05:55Z the day the floor went in: the narrow tier could not
# hold CONTENT_FLOOR_ITEMS, so the ladder reached 360 and the strip carried 45 lines with 32 of them older than
# two hours - a six-hour-old headline beside a live score reads as news now, and it is not. The tiers above the
# guard stay written down and are never in the ladder, so a wider one cannot come back by editing this line alone.
DISPLAY_TIERS = tuple(t for t in (120, 240, 360, 1440) if t <= DISPLAY_MINUTES_MAX)
assert DISPLAY_TIERS and DISPLAY_TIERS[0] == DISPLAY_MINUTES
assert list(DISPLAY_TIERS) == sorted(DISPLAY_TIERS)
assert max(DISPLAY_TIERS) <= DISPLAY_MINUTES_MAX
# The ladder above widens a busy screen; it cannot fill an empty one. Measured 2026-12-10 11:33Z on a full build
# with the publisher-list road on, counting the accepted lines in a window ending at each hour (Cairo):
# 04:00 Cairo 11 at the 120 tier and 113 at 240; 05:00 Cairo 4 and 45; 07:00 Cairo 4 and 8. So the ladder fills
# the strip on its own at 04:00 and 05:00, and at 07:00 it does not: four lines at 120 and eight at 240, and
# eight lines is not a thin strip, it reads as broken. The alternative to an older line there is not a fresher
# one; it is no line at all.
# So there is one window above the ladder that is not part of it: when the widest ladder tier still holds fewer
# lines than the gate's floor, the window opens to six hours, and every line outside the fresh window says so on
# itself (`outside_fresh_window` and `age_minutes`), so the screen prints an age instead of claiming the strip is
# two hours old. The order stays newest first.
# Six hours and not the whole build window: measured on the same build, the build window served 240 lines at
# 07:00 Cairo with 233 of them older than four hours and the oldest 876 minutes old, which is an archive rather
# than a strip. At six hours the same build held 41 lines with the oldest at 360 minutes - a full strip that
# still reads as today's news at seven in the morning, which is what a sport ticker at that hour is for.
DISPLAY_WINDOW_EMPTY = 360
# The boundary the flag is drawn at: a line older than this is outside the fresh window whatever the ladder did.
FRESH_WINDOW_MINUTES = 240
assert DISPLAY_WINDOW_EMPTY >= max(DISPLAY_TIERS)


# DISPLAY_MINUTES describes the screen. It never decides what to read. Two places used it to decide reads (4646,
# 3069) and both cost a desk its whole feed: the gate on the publisher's list and the switch to a desk's alternate
# address. Both read WINDOW_H now - list_serves and feed_content_is_stale - because the screen window says what
# shows and the build window says what is read. The next line that reads this number to choose an address is the
# same bug a third time.
def display_minutes(stats=None):
    """The display window this build used: the first tier that could fill the strip, or the narrow one."""
    minutes = ((stats or {}).get('window') or {}).get('minutes')
    return minutes if minutes in DISPLAY_TIERS + (DISPLAY_WINDOW_EMPTY,) else DISPLAY_MINUTES


def choose_display_window(items, now, previous_minutes=None):
    """The tier the strip is shown at, with what it holds.

    A window is kept while it holds CONTENT_FLOOR_ITEMS lines, widened when it cannot, and left for a narrower
    one only when that one holds twice the floor. The floor is the gate's own number, because the question is the
    same question: a strip the ladder calls filled and the gate calls empty is a strip that is both. Measured
    2026-12-10 04:07Z: the narrow tier held 5 lines and the gate went red on those 5 while the ladder, whose own
    floor was 5, called it filled - the wider tier held 167 lines from 23 sources.

    The doubling is the way back, not a second floor. At the floor itself a strip hovers between tiers on
    consecutive builds: one line ages out, it widens; one arrives, it narrows again. A screen that changes size
    every five minutes is its own defect, so the way back needs the narrower tier to hold more than it needs to
    stay.
    """
    floor = CONTENT_FLOOR_ITEMS
    counts = {m: sum(1 for it in items or () if age_minutes(it.get('published_at'), now) <= m)
              for m in DISPLAY_TIERS + (DISPLAY_WINDOW_EMPTY,)}
    start = previous_minutes if previous_minutes in DISPLAY_TIERS + (DISPLAY_WINDOW_EMPTY,) else DISPLAY_TIERS[0]
    chosen = DISPLAY_TIERS[-1]
    for minutes in DISPLAY_TIERS:
        if minutes >= start and counts[minutes] >= floor:
            chosen = minutes
            break
    for minutes in DISPLAY_TIERS:
        if minutes >= chosen:
            break
        if counts[minutes] >= floor * 2:
            chosen = minutes
            break
    # The ladder has a top and a night does not: when even the widest tier cannot fill the strip, the window
    # opens to the build window. A tier above the guard is not in the ladder - this is the one road to it, and
    # it is taken only when the alternative is a strip that reads as broken.
    if counts[chosen] < floor:
        chosen = DISPLAY_WINDOW_EMPTY
    return {'minutes': chosen, 'items': counts[chosen],
            'first_window_items': counts[DISPLAY_MINUTES], 'tier': DISPLAY_TIERS.index(chosen)
            if chosen in DISPLAY_TIERS else None,
            'empty_window': chosen == DISPLAY_WINDOW_EMPTY,
            'counts': {str(k): v for k, v in counts.items()}}


def doc_window(stats=None):
    """The window the file must declare: the one the screen actually shows.

    It is the tier the ladder settled on for this build, and it is stated in the file so the app and the gate
    read the same number the build used.
    """
    return display_minutes(stats)


# A 429 is a rate limit, not a dead desk. Measured this morning: shorouknews
# throttled in one build at 06:56Z and read again three minutes later, alarabiya_sport at 06:11 and
# elwatannews at 06:02 - three different feeds, each back in the next build. A gate that reddens on that is
# noise, and noise is what teaches everyone to ignore the colour. So a throttle is its own counter and does
# not colour the gate. What does colour it is the same feed throttled in this many builds running: that is a
# block, not a jitter, and the difference has to be visible in the block, not buried.
THROTTLE_STREAK_RED = 3
# A 429 and a 403 are different facts. Every jitter measured this morning was a 429
# (shorouknews, alarabiya_sport, elwatannews, each back in the next build); the 403 Akamai on alaraby_sport has stood
# since 8 December. A 429 is `throttled`, a 403 is `blocked`, and neither is the other's word. A blocked feed colours
# the gate on the same run of builds, and it COUNTS: it carries the days it has been blocked, and past
# BLOCKED_REVIEW_DAYS it says a person has to decide - drop the desk or change its address - instead of staying
# "known" for ever.
BLOCKED_STREAK_RED = 3
BLOCKED_REVIEW_DAYS = 7
# A source silent for this many days is dead, not quiet, and it moves to its own list that the gate does not
# read. The threshold is in days and not in builds because the build runs every couple of minutes: a count of
# builds measures the cron, not the source, and fifty builds is about two hours - long enough to declare a
# channel that posts once a day dead every single morning. Seven days sits past the five days of silence that
# already means "paused, and a person decided it", so a source is reviewed by a human before this fires, and a
# source that reaches it is not coming back on its own.
DEAD_AFTER_DAYS = 7
# The floor and the freshness a strip needs before a quiet desk stops colouring the
# gate. Both sit outside the measured range on 405 builds (in-window items min 38; newest item age max 54), so
# they cannot fire on a healthy night and they do fire on a dead one.
# CONTENT_FLOOR_ITEMS has two readers and one value: the gate asks whether the strip is being fed, and the display
# ladder asks whether its window is full enough to keep. They are the same question about the same strip, so a
# second copy of the number would only be a way for the two answers to drift apart.
CONTENT_FLOOR_ITEMS = 30
CONTENT_FRESH_MIN = 90

# a post is ticker news only when it names the sport itself; the words below are the ones these channels
# actually use. Nothing is inferred from a channel's name.
SPORT = ('مباراة', 'مباريات', 'الدوري', 'دوري', 'كأس', 'منتخب', 'هدف', 'أهداف', 'لاعب', 'لاعبين',
          'مدرب', 'انتقال', 'انتقالات', 'تشكيل', 'ملعب', 'بطولة', 'تصفيات', 'أبطال', 'ميركاتو',
          'إصابة', 'تعاقد', 'تجديد', 'كلاسيكو', 'مونديال', 'تنس', 'سلة', 'سباحة', 'ملاكمة',
          'فورمولا', 'أولمبياد', 'نتيجة', 'ترتيب', 'هاتريك', 'ركلة', 'حكم', 'صفقة', 'احتراف',
          'هدفين', 'ديربي', 'الليغا')
# a post that is plainly about something else stays out even if a sport word slips in
NOT_SPORT = ('اشتراك', 'خصم', 'كود خصم', 'انتخابات', 'سياسة', 'سياسي', 'اقتصاد', 'أسعار', 'دولار', 'طقس', 'صحة', 'تعليم',
             'مسلسل', 'فيلم', 'أغنية', 'زواج', 'طلاق', 'جريمة', 'حادث سير', 'وزير', 'برلمان',
             # The three Egyptian desks publish the whole paper, and "حكم" is the
             # referee in a sport sentence and a court ruling in a crime one. Measured live: two court stories
             # entered the ticker through that one word. These are the words the crime desk actually uses.
             'اختلاس', 'مؤبد', 'متهم', 'محكمة', 'جنايات', 'نيابة', 'حكم على', 'الحكم على', 'هيروين',
             'قضية', 'سرقة', 'اتهام')

TAG = re.compile(r'<[^>]+>')
# 2026-12-11 (parent): `<style>` and `<script>` carry text that TAG leaves behind - TAG removes the tag and keeps
# what is inside it. Measured on a real almasryalyoum article page that day: a 300-character CSS block landed in
# the middle of the story and would have been served as the news. The content of a style or script block is never
# the story, so it is dropped before the paragraphs are read.
STYLE_SCRIPT = re.compile(r'(?is)<(script|style)\b[^>]*>.*?</\1\s*>')

AR_RANGE = '\\u0600-\\u06ff'
AR_RE = re.compile('[%s]' % AR_RANGE)
TATWEEL = '\u0640'
# Standing labels that open a post. Closed on purpose, and only ever matched as the whole segment before a
# pipe: a label is decoration, the same word inside a sentence is content and is left alone.
LABELS = ('\u0631\u0633\u0645\u064a\u0627', '\u0631\u0633\u0645\u064a\u064b\u0627', '\u0639\u0627\u062c\u0644',
          '\u062d\u0635\u0631\u064a\u0627', '\u062e\u0627\u0635')
# The served file showed why a closed list of three spellings is not enough.
# Heads reading "رسميا |", "عاجل و رسميًا |" and "خافي هيرارز (صحفي) |" were still riding the
# front of real headlines: the first two carry no tatweel, and the third is a name card rather than a label
# word. A label is judged by what it says now, not by one spelling of it.
LABEL_WORDS = frozenset(('رسميا', 'رسمياً', 'رسميًا', 'عاجل', 'حصريا',
                        'حصرياً', 'خاص', 'مؤكد', 'اكيد', 'أكيد', 'الآن', 'عاجلا'))
# a role in brackets is an attribution, not part of the sentence: "خافي هيرارز (صحفي)"
ROLE_RE = re.compile(r'^[\(\[]?(?:صحفي|صحفية|مراسل|مراسلة|معلق|محلل|مذيع|مصدر)[\)\]]?$')
_DIACRITIC = re.compile('[\u064b-\u0652\u0670]')
_CONNECT = frozenset(('و', 'أو', 'او'))


def _bare(tok):
    return _DIACRITIC.sub('', tok or '').replace(TATWEEL, '')


_BRACKET = re.compile(r'^[\(\[].*[\)\]]$')


def _is_attribution(tok):
    """A person, a role, an outlet: the card in front of the story, never the story itself.

    "ستيف بيرسون (Team Talk) |" is the same shape as "خافي هيرارز (صحفي) |", so a bracketed group and a
    Latin-only word both count here. A Latin run at the head of a post is already gone by the time a title
    reaches this point, because the Arabic half is taken from its first Arabic letter.
    """
    bare = _bare(tok)
    if ROLE_RE.match(bare) or _BRACKET.match(bare):
        return True
    return bool(re.search('[A-Za-z]', bare)) and not AR_RE.search(bare)


def _is_label_word(tok):
    t = _bare(tok).strip('()[]').strip()
    if t in LABEL_WORDS:
        return True
    # "ورسميا" is "and officially": the connector rides along with the label word
    return t.startswith('و') and len(t) > 2 and t[1:] in LABEL_WORDS


def _is_decoration(tok):
    """A label, not part of the sentence: a hashtag, a handle, a stretched word, a standing label."""
    if not tok:
        return True
    if tok[0] in '#@':
        return True
    # a token that is only diacritics or tatweel is a mark, not a word: "رسميا ً |" splits into the word and its mark
    if not _bare(tok).strip():
        return True
    if TATWEEL in tok:
        return True
    if tok in LABELS or _bare(tok) in _CONNECT:
        return True
    # a token with no Arabic letter and no digit or Latin letter is punctuation or a symbol, never a word:
    # the arrow and the degree sign a post opens with belong to the label, not to the news
    if not AR_RE.search(tok) and not re.search(r'[0-9A-Za-z]', tok):
        return True
    return False


def _drop_decoration_head(t):
    """Keep what follows the first pipe when what precedes it is only a label.

    A stretched "officially" plus a hashtag eats fifteen characters of a 110 budget before the sentence
    begins. A hashtag inside the sentence is content, so only a leading run of them is dropped, and only
    when real text survives.
    """
    cut = [t.find(x) for x in SEPS if t.find(x) > 0]
    if not cut:
        return t
    at = min(cut)
    head, tail = t[:at], t[at + 1:]
    head_tokens = head.split()
    tail_clean = ' '.join(tail.split())
    words = [x for x in head_tokens if not _is_decoration(x) and not _is_attribution(x)]
    label = bool(head_tokens) and (not words or all(_is_label_word(x) for x in words))
    if ' '.join(_bare(x) for x in words) in BYLINES:
        # a byline or an outlet from the list: exact match, evidence in data/news_bylines.json
        label = True
    if not label and any(_is_attribution(x) for x in head_tokens):
        # a name card: a person, a role in brackets, then the story after the separator
        label = len(words) <= 3 and not any(v in ' '.join(words) for v in VERBS)
    if not label and len(head_tokens) <= 2:
        # a short non-Arabic tag like MD, or a one to three letter Arabic outlet name
        label = all((not AR_RE.search(x)) or len(x) <= 3 for x in head_tokens)
    if not label or len(tail_clean) < 20:
        return t
    toks = tail_clean.split()
    i = 0
    while i < len(toks) and (toks[i].startswith('#') or _is_decoration(toks[i])):
        i += 1
    out = ' '.join(toks[i:])
    return out if len(out) >= 20 else t


def _underscore(t):
    """An underscore between Arabic letters is a styling artifact; inside a Latin handle it is the name."""
    def repl(m):
        before = t[m.start() - 1] if m.start() else ''
        after = t[m.end()] if m.end() < len(t) else ''
        if before.isascii() and before.isalnum() and after.isascii() and after.isalnum():
            return m.group(0)
        return ' '
    return re.sub(r'_+', repl, t)


def tidy(t):
    """Per line: drop a label head, remove tatweel, join Arabic words an underscore split."""
    out = []
    for line in (t or '').split('\n'):
        line = _drop_decoration_head(line)
        line = line.replace(TATWEEL, '')
        line = _underscore(line)
        out.append(re.sub(r'[^\S\n]+', ' ', line).strip())
    return '\n'.join(out)


def arabic_letters(line):
    """How many Arabic letters a line carries, whatever else is on it.

    The strip needs words: a post of one flag emoji, one fire emoji, or a bare number is not a line with a
    short headline, it is a line with no headline. Counting letters rather than characters is what tells the
    two apart, because a character count treats "👀🔥" as two.
    """
    return len(re.findall(r'[\u0621-\u064a]', line or ''))


def arabic_run(line):
    """The Arabic part of a line that carries more than one language.

    A bilingual highlight title is the same headline twice and the Arabic half is the one this file serves.
    A leading number is not a foreign half: "5 \u0627\u0646\u062a\u0635\u0627\u0631\u0627\u062a" keeps its 5.
    """
    if not AR_RE.search(line or ''):
        return ''
    m = AR_RE.search(line)
    head = line[:m.start()]
    if re.search(r'[A-Za-z]', head) or '#' in head:
        return line[m.start():].strip()
    return line.strip()


def channel_title(html):
    """The channel's own display name, from the preview page title: a name, then a dash, then Telegram."""
    import html as _html
    m = re.search(r'<title>(.*?)</title>', html or '', re.S)
    if not m:
        return None
    t = _html.unescape(m.group(1)).strip()
    t = re.sub(r'\s*[\u2013\u2014-]\s*Telegram\s*$', '', t).strip()
    return t or None


def now_utc():
    return dt.datetime.now(dt.timezone.utc)


def get(url):
    req = urllib.request.Request(quote_url(url), headers={'User-Agent': UA})
    return urllib.request.urlopen(req, timeout=25).read().decode('utf-8', 'replace')


def clean(html):
    import html as _html
    t = re.sub(r'<br\s*/?>', '\n', html or '')
    t = TAG.sub(' ', t)
    t = _html.unescape(t)
    t = re.sub(r'[\u200e\u200f\u061c\u202a-\u202e\ufe0e\ufe0f\U000E0000-\U000E007F]', ' ', t)
    t = re.sub(r'https?://\S+', ' ', t)
    t = re.sub(r'[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u200d]+', ' ', t)
    # Before tidy(), while the tag is still one token. A tag is a label, never a
    # headline, and the line it was standing on is usually the only line the post has.
    t = HASHTAG_RAW.sub(' ', t)
    return tidy(t)


def norm(s):
    return ar.fold(s, form=None, keep=r'[^0-9a-z\u0600-\u06ff]+')


# The bar shows Arabic, and a hashtag inside an Arabic sentence is still Latin on
# the screen. A hashtag is a tag, not a headline, so it goes entirely. A Latin term the sentence needs is written
# in the Arabic name the reader knows, from this table and only this table: an unknown token is dropped rather
# than left in Latin. A capitalised Latin word is a name (player, club, outlet) and is kept, because a missing
# name is false data while an untranslated one is not; the count of those is what the run reports.
LATIN_TERMS = (
    # «والVAR» has to become «والفار», not «والالفار»: the proclitic that is already there is kept and only the
    # noun is replaced, so the Arabic reads as one word.
    (r'(?<![A-Za-z])((?:[وفبلك])?ال)?VAR(?![A-Za-z])', lambda m: (m.group(1) or 'ال') + 'فار'),
    (r'(?<![A-Za-z])Globe\s+Soccer(?![A-Za-z])', 'غلوب سوكر'),
    (r'(?<![A-Za-z])Okdiario(?![A-Za-z])', 'أوكدياريو'),
    (r'(?<![A-Za-z])MD(?![A-Za-z])', 'ماركا'),
)
HASHTAG = re.compile(r'#[\w\u0600-\u06ff]+')
# The tag as the channel wrote it - "#_لويس_انريكي_عن_سافونوف_______". The pattern
# above cannot see it, because tidy() turns the underscores into spaces first, and "# لويس انريكي" no longer
# looks like a hashtag. Then headline() strips the bare '#' and the tag becomes the news.
HASHTAG_RAW = re.compile(r'#[^\s|]+')
LATIN_WORD = re.compile(r'[A-Za-z][A-Za-z0-9_.+\-]*')
LATIN_NAME = re.compile(r'^[A-Z][a-z]+$')
EDGE_SEPARATORS = re.compile(r'^[\s|\u2022\-\u2013\u2014:/]+|[\s|\u2022\-\u2013\u2014:/]+$')


def latin_clean(title):
    """The headline as it can appear on an Arabic bar: no hashtags, known Latin terms in Arabic, names kept."""
    t = HASHTAG.sub(' ', title or '')
    for pat, rep in LATIN_TERMS:
        t = re.sub(pat, rep, t)
    kept = []

    def _drop(m):
        tok = m.group(0)
        if LATIN_NAME.match(tok):
            kept.append(tok)
            return tok
        return ' '

    t = LATIN_WORD.sub(_drop, t)
    t = re.sub(r'\s+([\u060c.:!\u061f])', r'\1', t)
    t = re.sub(r'\s{2,}', ' ', t).strip()
    t = EDGE_SEPARATORS.sub('', t).strip()
    return t, kept


# «(فيديو)» on the end of a real headline is the word the owner complained about, not
# the story. The tag comes off the text. The video drop rule is untouched and still removes actual clips, so
# this must never become a way back in for them: it edits the words, it does not decide what enters the file.
_VIDEO_TAG = re.compile(r'\s*[\(\[]\s*(?:ب?الفيديو|فيديو)\s*[\)\]]\s*$')
VIDEO_TAGS_STRIPPED = [0]


def strip_video_tag(title):
    """The title without a trailing parenthetical video tag. Counts how many came off in this run."""
    text = (title or '').strip()
    out = _VIDEO_TAG.sub('', text).strip()
    if out and out != text:
        VIDEO_TAGS_STRIPPED[0] += 1
        return out
    return title


# "the ticker cuts off suddenly". The longest line on
# the file was 269 characters - a whole quote from a channel - and the strip shows one line and does not
# ellipsize, so it ended mid-word with nothing to say it had been cut. The earlier rule here was "never cut for
# length, the surface ellipsizes on its own"; the screen says it does not. So the cut happens here, at a word
# boundary, with three dots, and the full text stays in the post the item links to. Three dots, not «…»:
# Noto Sans Arabic has no U+2026 glyph, and the app's font is not ours to assume - a missing glyph would put a
# box on the strip instead of a full stop.
# "after the Latin strip, remove an empty bracket pair together with the dangling
# word before it. That's not a judgement call, it's a rendering bug." The Latin strip takes the English token
# out of «عبرَ ال [X]» and leaves the bracket standing, so the line reads as a hole. Measured on the served
# file: 3 lines, all RealMadRIdArabic18 and mercato077.
_EMPTY_BRACKET = re.compile(r'(?:\s+(?:ال|ب|ل|ف|و|ك))?\s*[\(\[]\s*[\)\]]')


def drop_empty_brackets(text):
    """A bracket left holding nothing after the Latin strip is removed, and the word it hung on goes with it."""
    t = _EMPTY_BRACKET.sub('', text or '')
    t = re.sub(r'\s+([:،.؛])', r'\1', t)
    return ' '.join(t.split()).strip()


# "that box is a «|» in the title that your render font has no
# glyph for... the app draws Arabic with a font that isn't yours to assume either, so the data shouldn't carry
# them." Noto Sans Arabic has no glyph for | . x - - / (bullets and dashes): a separator the data cannot
# guarantee a glyph for is not a separator, it is a box on his screen. They become a comma here, in the same
# place as the Latin strip. Nothing numeric is touched: a slash between two digits is a season (2026/27), and a
# dash with no spaces is a score (2-1), so both survive.
_GLYPHLESS_SEP = re.compile(r'\s*(?:\|+|\u2022|\u00b7|\u2027)\s*')
_DASH_SEP = re.compile(r'\s+[\u2013\u2014-]\s+')
_SLASH_SEP = re.compile(r'(?<!\d)\s*/\s*(?!\d)')


# The same rule, taken to the whole line rather than a list of characters we happened
# to see. Anything outside the Arabic blocks, the digits and a short punctuation set is a glyph the app's font may
# not have. Measured on the served file when this went in: 8 lines carried one - the decorative box rule (14
# times, used as a separator), an asterisk, a math symbol, braces, an at sign and a zero-width space. A decorative
# rule becomes a comma like any other separator; a stray symbol becomes a space; an invisible character becomes
# nothing.
_BOX_RULE = re.compile(r'[\u2500-\u257F]+')
_SYMBOLS = re.compile(r'[\u2200-\u22FF\u2190-\u21FF\u2600-\u27BF\u2B00-\u2BFF*{}@#~^`<>\\]+')
_INVISIBLE = re.compile(r'[\u200B-\u200F\u2060\uFEFF]')


def safe_separators(text):
    """Separators that may have no glyph in the app's font become a comma; numbers are left alone."""
    t = _INVISIBLE.sub('', text or '')
    t = _BOX_RULE.sub('، ', t)
    t = _SYMBOLS.sub(' ', t)
    t = _GLYPHLESS_SEP.sub('، ', t)
    t = _DASH_SEP.sub('، ', t)
    t = _SLASH_SEP.sub('، ', t)
    t = re.sub(r'،\s*(?=[:،.؛])', '', t)
    t = re.sub(r'(?:،\s*){2,}', '، ', t)
    t = re.sub(r'\s+،', '،', t)
    t = re.sub(r'\s+', ' ', t).strip(' ،')
    # «ال» is a definite article, never a word: standing alone between spaces it is what a removed Latin token
    # left behind, so it goes with it
    t = re.sub(r'(?<=\s)ال(?=\s)', '', t)
    return re.sub(r'\s+', ' ', t).strip(' ،')


TITLE_MAX = 120


# Where a line is cut matters more than how far. Arabic hangs the meaning on the
# connector, so a line that stops on one reads as broken prose on a ticker - "خلال مشاركته في مران اليوم مع..."
# is the shape that reached the owner's screen. The cut now lands on a clause boundary, and never on a
# connector. TITLE_MAX stays at 120: a longer limit only moves the same broken edge further along the strip.
CLAUSE_MARKS = ('\u060c', '..', '.', '\u061b', ':', '\u061f', '!')  # ، .. . ؛ : ؟ !
DANGLING = ('و', 'أو', 'في', 'من', 'على', 'إلى', 'عن', 'مع', 'بعد', 'قبل', 'ضد', 'أمام', 'بين', 'حتى', 'أن',
            'التي', 'الذي', 'خلال', 'حول', 'عند', 'لدى', 'منذ', 'كما', 'لكن', 'ثم', 'بعدما', 'وهو', 'وهي',
            'وهم', 'كلما')


BODY_MAX = 600


# a remainder shorter than this is not a body a reader can use: it is the tail of a sentence whose head is the
# title. Measured 2026-12-10 on the 12 rows that repeat their title: the smallest remainder was 26 characters.
BODY_AFTER_TITLE_MIN = 20


BODY_COUNTERS = ('no_body_posts', 'no_body_articles', 'no_body_unreachable', 'articles_with_body', 'body_summary',
                 'body_ratio', 'body_ratio_base')


def body_counts_for_health(articles, stats):
    """Copy the body counters onto the dict the health block reads.

    2026-12-10: `label_body_kind` keeps its counters on the article cache and `source_health_block` reads `stats`, so
    the served file carried `body_counts` with every value null. A counter published empty is a counter nobody can
    read, which is what this one was added to end.
    """
    for key in BODY_COUNTERS:
        if key in (articles or {}):
            stats[key] = articles[key]
    return stats


def trim_repeated_titles(items):
    """Cut a title off the front of its own body on every row, carried or freshly built.

    2026-12-10: a row carried from the previous file keeps the body it was published with, so the trim inside build()
    never runs on it (2 of 114 rows at 13:56Z). A remainder that cannot stand alone leaves the row with no body
    rather than a fragment under its own headline.
    """
    for it in items or []:
        body = (it.get('body_ar') or '').strip()
        title = (it.get('title_ar') or '').strip()
        if not body or not title or not body.startswith(title):
            continue
        rest = body_after_title(title, body)
        if rest:
            it['body_ar'] = rest
        else:
            it.pop('body_ar', None)


def body_after_title(title, body):
    """The post's text without the headline it repeats, or '' when what is left cannot stand on its own.

    2026-12-10: `body_text` returns the whole post, and the title is its first line, so every post with more than a
    headline served its opening sentence twice. `startswith` is exact on purpose: a body that differs from the title
    by spacing only (measured the same day on f7aa846ab3df and 95980319c01e) is left whole, because cutting it on a
    guess would be editing a sentence nobody asked us to edit.
    """
    body = (body or '').strip()
    title = (title or '').strip()
    if not title or not body.startswith(title):
        return body
    rest = body[len(title):].lstrip()
    return rest if len(rest) >= BODY_AFTER_TITLE_MIN else ''


def body_text(text, source=None):
    """The whole post, in the source's own words, for a reader who wants the story and not just the bar's line.

    The bar carries one capped line, and a quote post lost everything after its first
    clause - "لويس انريكي عن سافونوف" was the tag, and the answer the man actually gave was never served. This
    runs the same clean() the line runs, so the body says exactly what the post said, minus the tags, the emoji
    and the channel's own signature: nothing here paraphrases and nothing here is a second reading of the text.
    """
    lines = []
    for line in clean(text).split('\n'):
        # a bullet or a dash is the channel's layout, not the story: the post writes "-لقد تحسّن" and the
        # reader should not be handed the dash
        line = re.sub(r'^[\s\-\u2013\u2014\u2022*|]+', '', line).strip()
        line = re.sub(r'^[\u060c,]+', '', line).strip()
        if line:
            lines.append(line)
    t = ' '.join(' '.join(lines).split())
    # every post in these channels ends with the channel's own signature: "🔵•••★ @PSG_Arabic_3 ★•••⚪" and a
    # rule of box characters under it. That is the channel signing itself, not something it reported.
    if source:
        i = t.find('@' + source)
        if i > 0:
            t = t[:i]
    t = re.split(r'[\u2501\u2500\u2015]{3,}', t)[0]
    t = re.sub(r'^[^0-9A-Za-z\u0600-\u06ff]+', '', t)
    # the post writes "-أنا سعيد" as a new bullet: the dash is glue, not a hyphen between two words
    t = re.sub(r'(?<=[.\u060c!\u061f:\s])[-\u2013\u2014](?=[^\s\d])', ' ', t)
    t = ' '.join(t.split())
    t = drop_empty_brackets(safe_separators(t))
    return t[:BODY_MAX].strip().rstrip(' \u060c,;\u2022*\u2605')


# ---- a picture that carries the news ----
# Measured on the served file 2026-12-08 07:57Z: 34 of 34 Telegram items are photo posts, so the picture is not
# the fault - the caption is, when it is a label pointing at the picture ("صحيفة الماركا، تشكيلة برشلونة
# المتوقعة اليوم."). Four items had a caption under 90 characters with the news inside the graphic. This reads
# that graphic, and only that case: a caption with the story in it is served as it always was.
GRAPHIC_TITLE_MAX = 90        # a caption shorter than this is not the story, the picture is
# 12, not 6. Measured on the committed file that day: 112 of 240 items are
# Telegram and 85 of them pass the caption gate, so the cap - not detection - was what held the reader at 6.
# 12 x 8 builds a day covers 96 pictures, enough for new captions without spending the build on all 85.
GRAPHIC_MAX_PER_BUILD = 12    # a cap so a busy hour cannot stall a build
# A carried post is retried once, and only when its own text says it is a lineup,
# with three a build as the ceiling. The goal is one more chance for a post that arrived on an earlier
# build, not a second pass over the file.
GRAPHIC_CARRY_MAX = 3
GRAPHIC_RETRY_WORD = re.compile(r'تشكيل|formation|\bXI\b', re.IGNORECASE)
GRAPHIC_RING_MIN = 0.75       # how much of a circle must be team colour before it counts as a shirt number
GRAPHIC_MIN_PLAYERS = 6       # fewer names than this is not a lineup, it is noise
# «لو العدد النهائي مش ١١، اعتبرها فاشلة». A pitch has eleven; nine names under a
# line that says تشكيلة is a lineup with a hole in it. Published anyway, and named as short, so the screen never
# claims a full eleven it does not have.
GRAPHIC_XI = 11
# «قارن بالحروف العربية المتشابهة (أ/إ/آ، ه/ة، ى/ي)» - two readers spell the same
# name differently and the difference is the letter, not the player.
_AR_LETTERS = str.maketrans({'أ': 'ا', 'إ': 'ا', 'آ': 'ا', 'ة': 'ه', 'ى': 'ي'})
# A table graphic carries names too, and the reader found 24 of them with no shirt
# number and one Arabic name between them. Measured on the real lineup the same day: 19 names, 9 numbers, 14
# mapped. A lineup is published only when it carries numbers OR names the app's own map knows.
GRAPHIC_MIN_NUMBERS = 5
GRAPHIC_MIN_MAPPED = 6
GRAPHIC_DIGIT_MAX = 99        # a shirt number, not a scoreline
TESS = shutil.which('tesseract')
TESS_LANGS = None             # asked once by _tess_langs(); None means not asked yet


# ---- the article behind a headline ----
# «الخبر ينزل كامل». Measured on the served file 2026-12-08 10:19Z: 109 of 167 items carried no body and all 58
# that did came from a Telegram channel, because a feed row is a headline and the article is the story. Four of
# the twelve desks hand us the publisher's own link, so the body is one request away: youm7 23, aawsat 2,
# almountakhab 1 = 26 items. The other eight hand us a news.google.com link whose page carries no publisher href
# (measured the same hour: 70 hrefs, 0 outside Google), so those stay headline-only until that route exists.
# A container guessed off the page would put the site's menu and its related links on the strip as the story,
# which is worse than the headline alone - so an unknown desk is counted, never attempted.
ARTICLE_CONTAINERS = (
    ('youm7.com', 'id="articleBody"'),
    ('aawsat.com', 'entry-article-inner'),
    ('almountakhab.com', 'class="article-body"'),
    # measured 2026-12-09 09:48Z on a real article page per desk: elwatan 16 paragraphs, kooora 22.
    # yallakora is absent on purpose: its article page answers 403 from the lane's own sandbox even when the
    # sitemap answers 200, so a match there is not a body and is counted as one rather than pretended.
    ('elwatannews.com', 'class="content-text-wrapper"'),
    ('kooora.com', 'id="article-body"'),
    # 2026-12-10 12:00Z: measured on the 11 filgoal rows the served file carried with no body - 11 of 11 gave a
    # story, 493 to 2259 characters over 5 to 13 paragraphs. `class="details"` appears twice on the page, the
    # byline first and the story second, so the outer `class="article"` div is the marker: it holds both, and the
    # byline and the date line are short enough that ARTICLE_PARA_MIN drops them.
    ('filgoal.com', 'class="article"'),
    # 2026-12-10: the wrapper, not `article-body` on its own - that substring is `article-body-wrap` on this page,
    # and the text sits inside `article-text-resize` under it. Measured: 16 paragraphs, 4872 characters.
    ('masrawy.com', 'class="article-body-wrap"'),
    # 2026-12-11 (parent): measured on the 2 btolat rows the served file carried with no body at 00:56Z. Both
    # pages answered 200 with an ordinary reader UA and gave the story from its first sentence, 2018 and 2339
    # characters, 6 paragraphs. `class="article-image-top"` is the marker that sits just above the story; the
    # page also carries `class="article-body"` further down and either one reads the same paragraphs, so the
    # earlier one is used to keep the byline and the picture caption out of the window.
    ('btolat.com', 'class="article-image-top"'),
    # 2026-12-11: measured on 12 almasryalyoum rows the served file carried with `body_kind: none` while the page
    # held the story. Page 4435348 opened at 15:30Z: the story sits in `<div class="article-details update-font">`,
    # paragraphs are `<p data-path-to-node="N" dir="rtl">`, and the whole article reads 2,903 Arabic characters
    # over 19 paragraphs. The desk had no entry here, so `article_body` counted it under `unknown_desk` and never
    # asked - the strip showed the headline of a story we could have had in full.
    ('almasryalyoum.com', 'class="article-details'),
    # aljazeera.net is absent on purpose Its robots.txt, read by the owner that day
    # (http 200, 1842 bytes), states the strongest form of the same rule: the content is available for personal
    # non-commercial use only, and every other use is forbidden, naming software development, machine learning, AI
    # and LLM training, text and data mining, building or offering an archived dataset or equivalent carrying their
    # content for others, and any commercial purpose; it also forbids using any device, tool or process designed to
    # mine or scrape the content by automated means without prior written permission. The named user-agents
    # (anthropic-ai, ClaudeBot, Claude-Web, GPTBot, ChatGPT-User, PerplexityBot, cohere-ai) are each Disallow: /,
    # which confirms the header rather than being the reason. The owner's rule is no source whose terms keep this
    # use out, so the desk stays out on the header and not on the crawler list. It had an entry here that no
    # build reached, because its rows link to Google and not to the site - a path that does not run today is still a
    # path, and a later change to how links are resolved would have started reading the site without anyone
    # remembering it was there. To bring the desk back, set its `body_match` and `list_news` flags and add the
    # container again: 'class="wysiwyg wysiwyg--all-content"', 9 paragraphs measured 2026-12-09.
)
ARTICLE_MAX_PER_BUILD = 10    # a cap so the first build after this lands cannot stall; the carry keeps what it got
# 2026-12-10: ten was not a cap, it was a number written once. The build attempted 10, every one of them gave a
# body, and 14 items inside the window still had a container marker and no page read - so the number, not the
# work, was what kept the strip short of text. The budget is now the work in front of it, capped: the build asks
# for `min(items in the window whose desk has a container, ARTICLE_BUDGET_CEILING)`. Twenty-four costs 14 extra
# requests on a build that already makes about 56 (+25%) and is the ceiling, not the target: a quiet window with
# eight candidates spends eight.
ARTICLE_BUDGET_CEILING = 40
# Measured 2026-12-10 11:24Z on a full build with the publisher-list road on: 34 items inside the window carried a
# container marker and only 24 were attempted, so ten readable stories were left behind by the number and not by
# the work - and every one of the 24 attempts came back with a body (`attempted 24 = with_body 24`). Measured
# again at 11:33Z with the ceiling at 34: 37 in the window, 34 attempted, 34 with a body, 8.7 seconds of fetching
# in the build; the ten requests above the old ceiling cost 2.7 of those seconds and every one of them came back
# with a body, so the raise buys ten lines of text on the strip, not ten attempts. At 40 the same build attempts
# all 37 that are in the window and all 37 come back with a body, for 3 more requests and 1.04 more seconds than
# 34 - so the ceiling sits above the window instead of cutting the tail off it, and a busy hour is bounded by the
# work in front of it.
# 2026-12-11 (parent): 900 was cutting the story, not the file. Measured on the served file at 00:56Z: 24 items
# carried a body and 7 of them were exactly 900 characters, and re-reading those same pages with the cap lifted
# gave 953 to 6830 characters (median 1450) - so the number on the strip was the cap, not the story. The ceiling
# is now above the longest page body measured (6830), which keeps a runaway page out of the file without cutting
# a real one. It is one constant: four literal 900-character slices further down cut the same body a second time,
# and they read it too now, because raising only this line would have moved the cut instead of removing it.
ARTICLE_BODY_MAX = 8000
# The backfill gets its own budget. Sharing ARTICLE_MAX_PER_BUILD would starve it on
# every ordinary build - a morning build takes more than ten new lines, so the first pass would spend the whole
# budget and the file's older stories would never be filled.
ARTICLE_BACKFILL_PER_BUILD = 12   # 2026-12-10: measured on the served file at 11:57Z, 20 rows of filgoal and
# kooora had a body one request away and the budget of 6 filled them over three builds; at 6 the fill cost about
# 8 seconds a build and the screen showed headlines meanwhile. The first pass keeps its own budget, so this one
# still cannot starve it.
ARTICLE_SITEMAP_PER_BUILD = 6  # the sitemap road gets its own budget, for the same reason the backfill has one
ARTICLE_PARA_MIN = 60         # a paragraph shorter than this is a caption, a credit or a button


# ---- which picture gets read first ----
# The six-picture budget went to the first six captions in channel order, and five of them were posters and quote
# cards while the real lineup waited behind them: measured on the served file 2026-12-08 10:19Z, attempted 6,
# too_few 5, weak 1, numbers 0, and the two lineup graphics of that hour (GOOL53 5788 and 5791) never got a turn.
# The filter is not the fault - the order is. A caption that says تشكيلة, or that lists names, is tried first.
LINEUP_WORD = re.compile(r'تشكيل')
GRAPHIC_ARABIC_MIN = 6        # the same bar as the Latin path: fewer names than this is not a lineup
# The count alone does not tell a pitch from a dense card. Measured the same day:
# GOOL53/5791 (a pitch, 11 circles) read 10 names of which 7 are names the app's own map carries; GOOL53/5788
# (a "team of the round" card, small type) read 8 names of which 1 was. So the Arabic path publishes only when
# the map recognises this many of them - the Arabic stand-in for GRAPHIC_MIN_MAPPED.
GRAPHIC_ARABIC_MAPPED = 5
# The Arabic graphics carry no shirt numbers at all, so GRAPHIC_MIN_NUMBERS and GRAPHIC_MIN_MAPPED cannot apply
# to them. What stands in their place is the lineup word in the caption plus the bar above.
GRAPHIC_ARABIC_STOP = frozenset((
    'التشكيل', 'التشكيلة', 'تشكيلة', 'تشكيل', 'الرسمي', 'الرسمية', 'الاحتياط', 'البدلاء',
    'المدرب', 'المدير', 'الفني', 'الجولة', 'الدوري', 'الليجا', 'الليغا', 'المثالية',
))


def _graphic_tools():
    """(Image, ImageOps) when Pillow is importable, else (None, None).

    The crop and the zoom are the whole reason the shirt numbers read at all - the
    number sits inside a coloured circle and tesseract's own segmentation turns that circle into a "©". The
    builder has no dependencies today, so the feature is switched off, not failed, when Pillow is missing.
    """
    try:
        from PIL import Image, ImageOps
        return Image, ImageOps
    except Exception:
        return None, None


def load_names_ar(path=None):
    """Latin player name -> Arabic, from the map the app already reads.

    Nothing here is transliterated and no name is guessed. The map is the app's own
    approved names (player_names_ar.json, 3907 entries, every one of them taken from 365scores); a name that is
    not in it is served exactly as the graphic spelled it.
    """
    try:
        with open(path or os.path.join(ROOT, 'player_names_ar.json'), encoding='utf-8') as f:
            return (json.load(f) or {}).get('names') or {}
    except Exception:
        return {}


def _fold_name(s):
    s = unicodedata.normalize('NFKD', s or '')
    s = ''.join(c for c in s if not unicodedata.combining(c))
    return re.sub(r'[^a-z ]+', ' ', s.lower()).strip()


def player_ar(latin, names_ar):
    """The Arabic name from the app's own map, or the Latin name as the graphic spelled it."""
    if not latin:
        return None
    row = names_ar.get(latin)
    if row and row.get('ar'):
        return row['ar']
    key = _fold_name(latin)
    if not key:
        return latin
    hits = {v['ar'] for k, v in names_ar.items() if _fold_name(k) == key and v.get('ar')}
    if len(hits) == 1:
        return hits.pop()
    # a graphic prints the short form - "Koundé" for "Jules Koundé" - and the surname is enough only when
    # exactly one player in the map carries it. Two is a different player, and then the Latin stands.
    last = key.split()[-1]
    hits = {v['ar'] for k, v in names_ar.items()
            if _fold_name(k).split()[-1:] == [last] and v.get('ar')}
    if len(hits) == 1:
        return hits.pop()
    return latin


# «مصدر مقفول ومكتوب إنه مقفول أحسن من مصدر مقفول بيتحاول من غير ما حد يعرف».
# Measured 2026-12-09 09:44Z, all nine mirror desks, robots.txt plus the usual feed paths plus each site's own
# declared sitemap, read down to the second level. Four answer with real article urls on the publisher, five
# have no list at all - and the five are recorded here so no later pass tries them again every build.
# written once, on the desk itself: a desk that declares `list_url` is read from the publisher's list first
PUBLISHER_LIST = {f['name']: f['list_url'] for f in FEEDS if f.get('list_url') and f.get('body_match', True)}
# A desk we do not read the list of, by policy and not by measurement. The row says so instead of leaving it unlabelled.
POLICY_CLOSED = {f['name']: 'robots.txt names AI crawlers with Disallow: /; no sitemap read of this publisher'
                 for f in FEEDS if f.get('list_url') and not f.get('body_match', True)}
# A site that answers and still has no list worth reading. This is a fact about the file, not about the network:
# measured 2026-12-09 09:50Z, filgoal's homepage was live the same minute all 83 of its sitemap sections ended at
# 2025-12-30, and shorouknews answers 200 with a sitemap full of 2012 pages and no dates. Neither changes from one
# runner to the next, so they are recorded here; a desk whose reason could change with the network is measured.
NO_USABLE_LIST = {
    'filgoal': 'answers 200; sitemap frozen at 2025-12-30, all 83 sections end there - the list is dead, not the site',
    'shorouknews': 'answers 200; sitemap.xml lists 2012-era pages and carries no dates',
}
# «publisher_list تبقى مقاسة في كل بيلد». One address per publisher, asked every build.
# btolat, almasryalyoum and alarabiya answered 403 from the lane's own sandbox and 200 with real content from
# another network in the same minute - which is a datacenter WAF, not a refusal - so nothing about them is written
# down. The run asks, and the row carries the code it got and when it asked.
PUBLISHER_PROBE = {
    # 2026-12-10: three of these asked a sitemap and reported its 200 as the desk's answer. Measured on the same
    # network in the same minute: yallakora's sitemap answers 200 / 196500 bytes while its front page answers 403,
    # its section page 403, and two of its article pages 403 - so the green number was for a page no reader opens,
    # and the rows it vouched for could never be filled. A probe now asks the page a reader opens. When that page
    # does not answer, the row says `article_unreachable` instead of borrowing a 200 from somewhere else.
    'elwatannews': 'https://www.elwatannews.com/',      # 200 / 169857; article 200 / 120156, so the desk reads
    'kooora': 'https://www.kooora.com/',                # 200 / 1211639; article 200 / 408135, so the desk reads
    'yallakora': 'https://www.yallakora.com/',          # 403 here and on every article: unreachable, not empty
    'btolat': 'https://www.btolat.com/rss',             # 403, as before: the desk refuses us outright
    # 2026-12-10: the sitemap is not the page a reader would read. Its 200 says nothing about section/index/8,
    # which is the address that lists articles with minute times (measured 10-12-2026 07:18 in a real browser,
    # and 403 to a plain GET from a second network). Asking the sitemap and reporting it as the desk's answer is a
    # green number for a page nothing reads, so this probe asks the page the reader would ask for.
    'almasryalyoum': 'https://www.almasryalyoum.com/section/index/8',
    'alarabiya_sport': 'https://www.alarabiya.net/sport',   # 403 from here since 2026-12-08, measured again today
    'filgoal': 'https://www.filgoal.com/',
    'shorouknews': 'https://www.shorouknews.com/',
}
# a reader's user agent, not the bot's: a probe is asking what a browser gets, and the answer to a bot UA is a
# different question than the one the row is meant to answer
PROBE_UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) '
            'Chrome/120.0 Safari/537.36')
PUBLISHER_PROBE_TIMEOUT = 10


def probe_code(url, timeout=None):
    """The status a publisher answers with, or None when the request never landed."""
    req = urllib.request.Request(quote_url(url), headers={'User-Agent': PROBE_UA, 'Accept': '*/*'})
    try:
        with urllib.request.urlopen(req, timeout=timeout or PUBLISHER_PROBE_TIMEOUT) as r:
            return getattr(r, 'status', None) or r.getcode()
    except urllib.error.HTTPError as e:
        return e.code
    except Exception:  # noqa: BLE001 - a timeout and a refused connection are both "no answer"
        return None


def probe_publishers(articles=None, fetch=None, now=None):
    """Ask every publisher once per build and record the code beside the minute it was asked.

    «قايمة ثابتة في الكود بتحوّل قياس لحكم». A row that says closed stays closed
    forever because nobody asks again. Nine requests a build is cheap, and the answer is the network's, not ours.
    """
    c = articles if articles is not None else {}
    fetch = fetch or probe_code
    stamp = (now or now_utc())
    if not isinstance(stamp, str):
        stamp = stamp.strftime('%Y-%m-%dT%H:%M:%SZ')
    got = c.setdefault('publisher_probe', {})
    for desk, url in PUBLISHER_PROBE.items():
        code = fetch(url)
        row = {'code': code, 'checked_at': stamp}
        if code != 200:
            # A desk we cannot open is a desk whose articles cannot be read, and the row says so in words rather
            # than leaving a bare code to be read as "throttled" or "empty this minute".
            row['article_unreachable'] = True
        got[desk] = row
    return got


def label_body_kind(items, articles=None):
    """Say on every row what its text is, and count the ones that have none honestly.

    «رقم بيقيس حاجة مش المفروض تتقاس بيفضل يبان عطل». A channel post is not a
    truncated article: t.me has no page to read, so a post that carries only its headline is complete at the
    length it has. Measured on the served file at 09:34Z: 135 of 201 rows had no body, and 27 of those were
    t.me posts - a number that can never go down and that nobody can act on. They are posts now, counted apart
    from the articles that are genuinely missing a body, so the remaining number is one a fix can move.
    """
    c = articles if articles is not None else {}
    # 2026-12-10: the counters are set, not accumulated. This function is called twice a build - once before the
    # sitemap pass and once after it - and setdefault kept the first call's numbers, so every label was counted
    # twice: the served build at 10:28Z reported 32 posts and 56 articles without a body while the file itself
    # held 16 and 30. A count that doubles when the same code runs again is not a measurement.
    c['no_body_posts'] = 0
    c['no_body_articles'] = 0
    c['no_body_unreachable'] = 0
    c['articles_with_body'] = 0
    c['body_summary'] = 0
    c.setdefault('publisher_list', {})
    c.setdefault('publisher_list_unprobed', {})
    for it in items or []:
        src = it.get('source') or ''
        probe = (c.get('publisher_probe') or {}).get(src) or {}
        if src in NO_USABLE_LIST or src in POLICY_CLOSED:
            it['publisher_list'] = False
            c['publisher_list'][src] = c['publisher_list'].get(src, 0) + 1
        elif src in PUBLISHER_LIST:
            # the list is known; the row says whether the network answered for it this build
            it['publisher_list'] = True if probe.get('code') == 200 else None
            if it['publisher_list'] is None:
                c['publisher_list_unprobed'][src] = c['publisher_list_unprobed'].get(src, 0) + 1
        elif src in PUBLISHER_PROBE:
            it['publisher_list'] = None      # asked, and no list we can vouch for: unknown, not closed
            c['publisher_list_unprobed'][src] = c['publisher_list_unprobed'].get(src, 0) + 1
        # 2026-12-10: this read the url first, so a t.me row was called a post whether or not it carried any text,
        # and 14 rows on the served file at 13:43Z said `post` with no `body_ar` key at all. Measured, not assumed:
        # every one of the 14 was opened on t.me, and all 14 are a single sentence - the channel published a
        # headline and there was no body to lose. The label was the only thing wrong. A label that promises a body
        # it does not have is the defect itself: the question is now "does this row carry text", and where it came
        # from only refines the answer. A post with text is still a post; a post without one is `none`.
        row_body = (it.get('body_ar') or '').strip()
        from_post = bool(post_path(it.get('url') or ''))
        if row_body:
            # a lead the outlet put in its feed is a summary, not the article; a page we read is the article
            it['body_kind'] = ('summary' if it.get('body_from') == 'feed_summary'
                               else ('post' if from_post else 'article'))
            # the ratio counts articles: a post that carries text was never in it and stays out, so the number
            # keeps meaning what it meant before this change
            if not from_post:
                c['articles_with_body'] += 1
            if it['body_kind'] == 'summary':
                c['body_summary'] += 1
        elif from_post:
            it['body_kind'] = 'none'
            # a channel post carries the whole post; when the preview holds no more than the headline, the source
            # published a headline and there was no body to lose - said on the row instead of left to a guess
            it.setdefault('body_absent', 'preview_has_title_only')
            c['no_body_posts'] += 1
        elif probe.get('article_unreachable'):
            # the desk's own page did not answer this build, so this row cannot be filled by us at all. It stays
            # on the strip as a headline and it leaves the body ratio, which measures what a fix could move.
            it['body_kind'] = 'none'
            it['body_unreachable'] = True
            # 2026-12-11: the row says which refusal it is, so the screen shows a headline on purpose and not by
            # accident - yallakora answers 403 on every article page, and that is not a story we lost.
            it.setdefault('body_absent', 'source_refused_%s' % (probe.get('code') or 'unreachable'))
            c['no_body_unreachable'] += 1
        else:
            it['body_kind'] = 'none'
            # «عنوان وبس» is not an acceptable state on its own: the row carries the reason the story is missing,
            # written by the pass that tried to read it, and `not_read` when no pass has reached it yet
            it.setdefault('body_absent', 'not_read')
            c['no_body_articles'] += 1
        # 2026-12-10: what we hold, next to what the source published. `text` and `image` are measurements; a
        # row whose picture was never read carries no `body_have` at all rather than claiming `none`.
        if (it.get('body_ar') or '').strip():
            it['body_have'] = 'text'
        elif it.get('has_image') is True:
            it['body_have'] = 'image'
        elif it.get('has_image') is False:
            it['body_have'] = 'none'
    # the ratio a reader would be told about: articles the network could reach, and how many carry a body. A
    # channel post has no page to read and an unreachable desk has no page we can open, so neither sits in the
    # denominator - counting them made the number look stuck at a level no fix could move.
    base = c['articles_with_body'] + c['no_body_articles']
    c['body_ratio_base'] = base
    c['body_ratio'] = round(100.0 * c['articles_with_body'] / base, 1) if base else None
    return c


def norm_title(t):
    t =ar .fold (t ,form =None ,marks =ar .MARKS_LONG ,letters =('\u0623\u0625\u0622\u0671\u0649',
    '\u0627\u0627\u0627\u0627\u064a'),
    lower =False ,digits ='ascii',keep ='all')
    t =re .sub (r'[\u00ab\u00bb()\[\]{}"\'\u201c\u201d\u2018\u2019.,:;\-\u2013\u2014!?\u061f|/\\]+',' ',t )
    return re .sub (r'\s+',' ',t ).strip ()


def sitemap_titles(desk, fetch=None):
    """{normalised title: [(url, raw title)]} from the publisher's own list, or {} when the desk has none."""
    url = PUBLISHER_LIST.get(desk)
    if not url:
        return {}
    try:
        body = (fetch or get)(url)
    except Exception:  # noqa: BLE001
        return {}
    import html as _html
    idx = {}
    for block in re.findall(r'<url>(.*?)</url>', body, re.S):
        loc = re.search(r'<loc>\s*([^<]+?)\s*</loc>', block)
        ti = re.search(r'<news:title>\s*(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?\s*</news:title>', block, re.S)
        if not (loc and ti):
            continue
        idx.setdefault(norm_title(_html.unescape(ti.group(1)).strip()), []).append(
            (_html.unescape(loc.group(1)).strip(), _html.unescape(ti.group(1)).strip()))
    return idx


def sitemap_body(items, articles, fetch_list=None, fetch_body=None, limit=None):
    """Give a mirrored row the publisher's own url and text when exactly one headline in the publisher's list matches.

    «لو طابقت عنوان غلط، البودي اللي هيطلع خبر تاني. والبودي الغلط أسوأ من الفاضي بكتير».
    So a row is filled only on a single exact match after normalisation; two candidates is a skip, never a pick, and
    the counters say which of the three happened for every row: sitemap_matched, sitemap_missing, sitemap_ambiguous.
    sitemap_raw_diff counts the matches whose raw titles were not byte-identical - it must stay small, because a big
    number means the normalisation is agreeing with things a reader would call different headlines.
    """
    c = articles if articles is not None else {}
    for k in ('sitemap_matched', 'sitemap_missing', 'sitemap_ambiguous', 'sitemap_raw_diff', 'sitemap_no_body'):
        c.setdefault(k, 0)
    budget = ARTICLE_SITEMAP_PER_BUILD if limit is None else limit
    spent = 0
    cache = {}
    for it in items or []:
        desk = it.get('source') or ''
        if desk not in PUBLISHER_LIST or it.get('body_from') == 'page':
            continue
        if (it.get('body_kind') or '') == 'post':
            continue
        if spent >= budget:
            break
        if desk not in cache:
            cache[desk] = sitemap_titles(desk, fetch=fetch_list)
        cands = cache[desk].get(norm_title(it.get('title_ar') or '')) or []
        if not cands:
            c['sitemap_missing'] += 1
            continue
        if len(cands) > 1:
            c['sitemap_ambiguous'] += 1
            continue
        url, raw = cands[0]
        spent += 1
        body = (fetch_body or article_body)(url, it.get('title_ar') or '', c)
        if not body:
            c['sitemap_no_body'] += 1
            continue
        it['body_ar'] = body
        it['body_kind'] = 'article'
        it['url'] = url                      # the publisher's own address, so the reader lands on the story
        c['sitemap_matched'] += 1
        if raw != (it.get('title_ar') or '').strip():
            c['sitemap_raw_diff'] += 1
    return c


def fill_bodies_newest_first(candidates, articles, fetch=None, limit=None, in_window=None):
    """Spend the article budget on the newest stories in the whole build.

    The cap is one number for the build, but it used to be spent inside the loop that turns each feed's rows into
    items, so the ten requests went to the first desk read and a headline two hours older could take a body the
    newest one never got. Candidates are collected in every feed, then ordered by their own published_at and
    spent from the top, so the budget follows the clock. A candidate whose desk has no container marker is left
    alone: the count of those is `no_container_desk`, taken in build().
    """
    c = articles if articles is not None else {}
    fetch = fetch or article_body
    # The work the budget is for: a line that will be on the strip, whose desk has a container marker, and that
    # still has no page behind it. Counted here so the log carries the number the next build can be read against,
    # instead of a total nobody can act on.
    pool = [pair for pair in candidates or []
            if (pair[0].get('body_from') or '') != 'page' and article_container(pair[1])
            and (in_window is None or any(pair[0] is it for it in in_window))]
    c['in_window_with_container'] = len(pool)
    budget = min(len(pool), ARTICLE_BUDGET_CEILING) if limit is None else limit
    ordered = sorted(pool, key=lambda pair: pair[0].get('published_at') or '', reverse=True)
    for item, url in ordered:
        if c.get('attempted', 0) >= budget:
            break
        if not article_container(url):
            continue
        c['attempted'] = c.get('attempted', 0) + 1
        pic = {}
        try:
            body = fetch(url, item.get('title_ar') or '', c, None, pic)
        except TypeError:
            body = fetch(url, item.get('title_ar') or '', c)
        if pic.get('url') and not item.get('image_url'):
            item['image_url'] = pic['url']
            item['image_url_source'] = 'og:image'
        if body:
            item['body_ar'] = body
            item['body_from'] = 'page'
            c['with_body'] = c.get('with_body', 0) + 1
    return c


def backfill_bodies(items, articles, fetch=None, limit=None):
    """Give a story that is already on the file the body it never got, newest first, inside the build's budget.

    «الخبر ينزل كامل». The body is fetched once, when a line is first built, and the
    comment there says a carried item keeps the body it already has - but an item that never got one keeps
    nothing. Measured on the served file at 09:34Z: 201 items, 66 with a body, and every item without one was
    older than the ones with one (youm7: body on the 12-to-162-minute rows, nothing on the 282-to-553 ones). So
    the file fills up with headlines whose story was never fetched, and the screen shows one line where the
    owner asked for the whole piece. This runs on the list that actually ships, so it spends the budget on what
    the reader can open, and it stops at the same ARTICLE_MAX_PER_BUILD the first pass uses.
    """
    fetch = article_body if fetch is None else fetch
    c = articles if articles is not None else {}
    limit = ARTICLE_BACKFILL_PER_BUILD if limit is None else limit
    c.setdefault('backfilled', 0)
    c.setdefault('backfill_attempted', 0)
    c.setdefault('no_container_desk', 0)
    for it in items or []:
        if c['backfill_attempted'] >= limit:
            break
        if (it.get('body_ar') or '').strip() or not it.get('url'):
            continue
        # 2026-12-10: a desk with no container in the map cannot answer, so it is counted here and does not spend
        # the budget. Measured the same minute: kooora's 9 bodyless rows and filgoal's 11 all gave a story when
        # asked, while yallakora and btolat answer 403 - so the budget belongs to the desks the reader can open.
        if not article_container(it.get('url')):
            c['no_container_desk'] = c.get('no_container_desk', 0) + 1
            continue
        c['backfill_attempted'] += 1
        why = {}
        pic = {}
        try:
            body = fetch(it['url'], it.get('title_ar') or '', c, why, pic)
        except TypeError:
            # an injected reader that takes the three original arguments (the tests do) still works; the reason
            # stays unset for it rather than turning a fetch into an error
            body = fetch(it['url'], it.get('title_ar') or '', c)
        if pic.get('url') and not it.get('image_url'):
            it['image_url'] = pic['url']
            it['image_url_source'] = 'og:image'
        if body:
            it['body_ar'] = body
            c['backfilled'] += 1
        elif why.get('reason'):
            # every row that keeps a headline instead of a story says why it has no story
            it['body_absent'] = why['reason']
    return c


def get_bytes(url):
    req = urllib.request.Request(quote_url(url), headers={'User-Agent': UA})
    return urllib.request.urlopen(req, timeout=25).read()


def post_image_url(html):
    """The picture a post's caption points at, from the post's own embed page.

    The emoji are background images too, so they are skipped by their own host
    (telegram.org/img/emoji) and the first file left is the post's picture.
    """
    for u in re.findall(r"background-image:url\('([^']+)'\)", html or ''):
        if 'telegram.org/img/emoji' in u:
            continue
        if u.startswith('//'):
            u = 'https:' + u
        if u.startswith('http'):
            return u
    return None


def article_container(url):
    """The container marker for a desk's article page, or None when this build has no way to read that desk.

    2026-12-10: one place answers "can this desk be read at all", because two callers spend a per-build budget on
    the answer. Measured on the served file at 11:57Z: the backfill made 6 attempts and came back with 1 body,
    because yallakora and btolat answer 403 and the desks with no marker cannot be read, and each of them took a
    slot away from a desk that could. The map is the fact; the network is asked after.
    """
    host = (urllib.parse.urlsplit(url or '').netloc or '').lower()
    if host.startswith('www.'):
        host = host[4:]
    return next((m for h, m in ARTICLE_CONTAINERS if host == h or host.endswith('.' + h)), None)


OG_IMAGE_FIRST = re.compile(r'<meta[^>]+property=["\']og:image["\'][^>]*content=["\']([^"\']+)["\']', re.I)
OG_IMAGE_LAST = re.compile(r'<meta[^>]+content=["\']([^"\']+)["\'][^>]*property=["\']og:image["\']', re.I)


def og_image_url(page):
    """The picture the publisher's own page declares, or None.

    2026-12-12 (owner): `article_body` already fetches this page for its paragraphs and threw the rest of the HTML
    away, so the picture was in hand and never written. Measured on the served news.json: 0 of 140 rows carried
    `image_url`, while 109 of the pages behind them declared one. No second request: the tag is read from the same
    response.
    """
    for rx in (OG_IMAGE_FIRST, OG_IMAGE_LAST):
        m = rx.search(page or '')
        if m:
            u = m.group(1).strip()
            if u.startswith('//'):
                u = 'https:' + u
            return u if u.startswith(('http://', 'https://')) else None
    return None


def image_is_absolute(url):
    """Whether the app can load this address on its own. A bare filename or a relative path is not one."""
    return bool(re.match(r'^https?://[^\s/?#]+\.[^\s]+$', url or ''))


def label_images(items):
    """`image_url` is the only place a picture lives; `has_image` is read off it and never computed beside it.

    2026-12-12 (owner): the served file carried `has_image` on 43 of 140 rows, `image_url` on none and
    `body_have: image` on none, because the flag was written on one branch of one loop and `body_have` on another.
    A flag absent on two thirds of the rows is not a measurement.
    """
    seen = 0
    for it in items or []:
        seen += 1
        u = it.get('image_url')
        if not u:
            it.pop('image_url', None)
            it.pop('image_url_source', None)
        it['has_image'] = bool(u)
        if (it.get('body_ar') or '').strip():
            it['body_have'] = 'text'
        elif u:
            it['body_have'] = 'image'
        else:
            it['body_have'] = 'none'
    return seen


def check_images(items):
    """Refuses the file when a picture field the app reads cannot be read. Returns the rows it walked.

    A warning here would be the same defect one level up: the row would ship with an address the app cannot load
    and nothing would say so. Every count is printed, passing rows included, so a guard that walked nothing
    cannot read as a guard that passed.
    """
    bad, seen, with_url = [], 0, 0
    for it in items or []:
        seen += 1
        u = it.get('image_url')
        if u:
            with_url += 1
            if not image_is_absolute(u):
                bad.append((it.get('id'), 'image_url_not_absolute', u))
        if bool(it.get('has_image')) is not bool(u):
            bad.append((it.get('id'), 'has_image_disagrees_with_image_url', it.get('has_image')))
    for row in bad[:10]:
        print('::error::%s on %s: %r' % (row[1], row[0], row[2]))
    if bad:
        raise SystemExit('refused write: %d image field(s) unreadable, of %d rows walked' % (len(bad), seen))
    print('image fields: %d rows walked, %d carry image_url, %d carry none' % (seen, with_url, seen - with_url))
    return seen


def article_body(url, title, counter=None, why=None, image=None):
    """The article's own text from the publisher's page, or None.

    Only a desk whose article container we know is read. Measured the same day: youm7
    answers with 10 paragraphs inside id="articleBody", aawsat 21 inside entry-article-inner (its first <p> is
    the headline), almountakhab 16 inside class="article-body".
    """
    import html as _html
    c = counter if counter is not None else {}
    def _no(reason):
        # the reason travels with the row: "the strip shows a headline" is only acceptable when the file says why
        if isinstance(why, dict):
            why['reason'] = reason
        return None
    marker = article_container(url)
    if not marker:
        c['unknown_desk'] = c.get('unknown_desk', 0) + 1
        return _no('no_reader_for_desk')
    try:
        # The publisher's link carries the headline in Arabic, unencoded, and urllib refuses
        # a non-ASCII URL outright - measured in the runner at 10:56Z, the first build after this landed:
        # articles {attempted: 10, errors: 10} and not one request left the machine. The link is quoted first.
        page = get(urllib.parse.quote(url, safe=':/?&=%#'))
    except Exception as e:
        c['errors'] = c.get('errors', 0) + 1
        return _no('source_refused_403' if getattr(e, 'code', None) == 403 else 'source_unreachable')
    if isinstance(image, dict):
        # the same response that carries the paragraphs carries the picture's address
        found = og_image_url(page)
        if found:
            image['url'] = found
    at = page.find(marker)
    if at < 0:
        c['no_container'] = c.get('no_container', 0) + 1
        return _no('page_has_no_story')
    head = norm(title or '')
    paras = []
    for raw in re.findall(r'<p[^>]*>(.*?)</p>', STYLE_SCRIPT.sub(' ', page[at:at + 60000]), re.S):
        text = re.sub(r'\s+', ' ', TAG.sub(' ', _html.unescape(raw))).strip()
        if len(text) < ARTICLE_PARA_MIN:
            continue
        # the container opens with the headline itself (measured on aawsat), and the strip already prints the
        # title above the body, so the same line is not stored twice
        if head and norm(text).startswith(head[:40]):
            continue
        paras.append(text)
    body = ' '.join(paras).strip()
    if len(body) <= len(title or '') + 20:
        c['too_short'] = c.get('too_short', 0) + 1
        return _no('page_has_no_story')
    return body[:ARTICLE_BODY_MAX]


def _ocr_tsv(image_path, psm, workdir):
    """tesseract's own word boxes: [(left, top, width, height, conf, text)] for one page-segmentation mode."""
    base = os.path.join(workdir, 'ocr%d' % psm)
    try:
        subprocess.run([TESS, image_path, base, '-l', 'eng', '--psm', str(psm), 'tsv'],
                       capture_output=True, text=True, timeout=90)
        with open(base + '.tsv', encoding='utf-8') as f:
            lines = f.read().splitlines()[1:]
    except Exception:
        return []
    rows = []
    for line in lines:
        f2 = line.split('\t')
        if len(f2) < 12 or not f2[11].strip():
            continue
        try:
            rows.append({'l': int(f2[6]), 't': int(f2[7]), 'w': int(f2[8]), 'h': int(f2[9]),
                         'conf': float(f2[10]), 'text': f2[11].strip()})
        except ValueError:
            continue
    return rows


def _ring_score(px, W, H, cx, cy, r=26):
    """How much of a circle at this centre is team colour - the shirt number sits in that circle."""
    hit = seen = 0
    for a in range(0, 360, 10):
        x = int(cx + r * math.cos(math.radians(a)))
        y = int(cy + r * math.sin(math.radians(a)))
        if not (0 <= x < W and 0 <= y < H):
            continue
        rr, gg, bb = px[x, y]
        seen += 1
        if (rr > 120 and rr - gg > 60) or (bb > 95 and bb - rr > 45):
            hit += 1
    return hit / float(seen or 1)


def _find_disc(px, W, H, box, r=26):
    """The circle directly above a name: the number is over the player, the name is under it."""
    cx0 = box['l'] + box['w'] // 2
    best = (0.0, None)
    for cy in range(max(0, box['t'] - 66), max(1, box['t'] - 4)):
        for cx in range(max(0, cx0 - 16), min(W, cx0 + 17)):
            score = _ring_score(px, W, H, cx, cy, r)
            if score > best[0]:
                best = (score, (cx, cy))
    return best


def _read_one(im, ImageOps, cx, cy, workdir, r):
    Image, _unused = _graphic_tools()
    crop = im.crop((cx - r, cy - r, cx + r, cy + r)).convert('L')
    crop = crop.resize((crop.width * 10, crop.height * 10), Image.LANCZOS)
    crop = ImageOps.expand(crop, border=40, fill=255)
    path = os.path.join(workdir, 'digit%d.png' % r)
    crop.save(path)
    try:
        out = subprocess.run([TESS, path, 'stdout', '-l', 'eng', '--psm', '7',
                              '-c', 'tessedit_char_whitelist=0123456789'],
                             capture_output=True, text=True, timeout=30).stdout.strip()
    except Exception:
        return None
    return int(out) if re.fullmatch(r'\d{1,2}', out) and 1 <= int(out) <= GRAPHIC_DIGIT_MAX else None


def _read_digit(im, cx, cy, workdir):
    """The number inside a circle, read from three zooms and published only when two of them agree.

    Measured 2026-12-08 on the mercato077 lineup, 20 circles, ground truth read off the picture by eye: a single
    zoom answered 18 of 20 correctly and answered "1" for both 11s, because at that crop the second stroke is
    clipped. Requiring two of three zooms (r=15, 17, 19) to agree kept 7 of the 20 and every one of the 7 was
    right. A wrong shirt number on the strip is worse than a name without one, so the two-read rule stands.
    """
    Image, ImageOps = _graphic_tools()
    reads = [_read_one(im, ImageOps, cx, cy, workdir, r) for r in (15, 17, 19)]
    for value in set(v for v in reads if v is not None):
        if reads.count(value) >= 2:
            return value
    return None


def _tess_langs():
    """The languages this machine's tesseract can read, asked once.

    `ara` is what reads an Arabic lineup graphic, and the runner had only `eng` until
    the workflow installed it. A pass in a language that is not there fails silently and looks exactly like a
    graphic with nothing on it, so the language is checked before it is asked for.
    """
    global TESS_LANGS
    if TESS_LANGS is None:
        TESS_LANGS = set()
        if TESS:
            try:
                out = subprocess.run([TESS, '--list-langs'], capture_output=True, text=True, timeout=30).stdout
                TESS_LANGS = {l.strip() for l in out.splitlines()[1:] if l.strip()}
            except Exception:
                TESS_LANGS = set()
    return TESS_LANGS


def _arabic_name(raw):
    """One name off an Arabic OCR line, or None.

    tesseract hands back the graphic's own furniture around the name - a lone «©», a shirt number read as «0», a
    stray letter - so tokens are cleaned one at a time and what survives has to read as a name: one to four
    Arabic words of three letters or more, no Latin, no digits, and none of the words every graphic carries.
    """
    tokens = []
    for tok in re.split(r'\s+', (raw or '').strip()):
        tok = re.sub(r'[\u064b-\u0652\u0670\u0640]', '', tok).strip('.,:;•|()[]«»"\'-')
        if not re.match(r'^[\u0621-\u064a]{3,}$', tok):
            continue
        if tok in GRAPHIC_ARABIC_STOP:
            continue
        tokens.append(tok)
    # three words is a full name; four is two names tesseract read as one line ("كريم أدييمي فيرمين لوبيز"),
    # and a merged line is not a player
    if not tokens or len(tokens) > 3:
        return None
    name = ' '.join(tokens)
    return name if len(name) >= 4 else None


def _ar_lines_from_tsv(tsv, scale):
    """The name lines of one OCR pass, split where the gap between words is a column gap, not a space.

    «رودري دانييل أولمو» came back as one name - two players read off one line - and
    a three-token line passes the one-to-three-word rule, so the text alone cannot tell them apart. The pixels
    can: on GOOL53/5791 the words of one name sit 3-14px apart and two names sit 56px or more. The line is split
    at the wide gaps and each part is read right to left, because tesseract hands the words back in visual order.
    """
    rows = {}
    for line in (tsv or '').splitlines()[1:]:
        f = line.split('\t')
        if len(f) < 12 or f[0] != '5':
            continue
        text = f[11].strip()
        if not text:
            continue
        try:
            left, top, width, height = (int(f[6]) // scale, int(f[7]) // scale,
                                        int(f[8]) // scale, int(f[9]) // scale)
        except ValueError:
            continue
        rows.setdefault((f[2], f[3], f[4]), []).append((left, top, width, height, text))
    out = []
    for words in rows.values():
        words.sort()
        heights = sorted(w[3] for w in words)
        gap_min = max(2.2 * (heights[len(heights) // 2] or 1), 18)
        run = [words[0]]
        for prev, cur in zip(words, words[1:]):
            if cur[0] - (prev[0] + prev[2]) > gap_min:
                out.append(_run_box(run))
                run = [cur]
            else:
                run.append(cur)
        out.append(_run_box(run))
    return out


def _run_box(words):
    """One name line: its text right to left, and the middle of the box it was read from."""
    left = min(w[0] for w in words)
    right = max(w[0] + w[2] for w in words)
    top = min(w[1] for w in words)
    bottom = max(w[1] + w[3] for w in words)
    return {'text': ' '.join(w[4] for w in reversed(words)),
            'cx': (left + right) / 2.0, 'cy': (top + bottom) / 2.0}


def graphic_players_ar(image_path, workdir=None):
    """The Arabic names printed on a lineup graphic, from three passes at two sizes.

    Measured on GOOL53/5791 - a pitch, eleven circles, an Arabic name under each and
    no shirt numbers at all - tesseract with `ara` read 2-3 names at native size, six exactly as the app's map
    spells them at 2x with psm 11, and ten of the eleven across 2x/psm 11, 2x/psm 6 and 3x/psm 11. One pass is
    not a read, which is the same lesson the shirt numbers taught.
    """
    return [p['ar'] for p in graphic_players_ar_pos(image_path, workdir)]


# A card graphic - two teams side by side, a shirt per player, a name under each - is out of reach, and the reason
# is the picture rather than the reader. Measured 2026-12-09 on d_s29/12434 (a Barcelona v Arsenal team sheet):
# the largest picture Telegram's public pages hand over is the embed page's 680x800, while the post page's own
# og:image is 272x320; on a two-column card that leaves each name about ten pixels tall, and tesseract's Arabic
# model needs roughly twenty to thirty. Six whole-image variants (grayscale, autocontrast, threshold 175, sharpen,
# 4x, at psm 11 and psm 6) mapped 0 of the 22 names; sixteen name boxes taken from tesseract's own TSV and cropped
# at 8x mapped 0 of 22; a bright-only digit mask read 2-3 of the 22 shirt numbers; one hand-made tight crop of a
# single name read «اردا غولير», which the map resolves to «أردا جولر». The pitch graphics are the other way round:
# GOOL53/5791 reads 10 of 11 names and 8 of them resolve, which clears GRAPHIC_ARABIC_MIN and GRAPHIC_ARABIC_MAPPED
# and publishes. The channels that post confirmed team sheets post the pitch shape, so the card family stays out
# until a larger picture of it is available - the fix would be a bigger source, not a different setting.
def graphic_players_ar_pos(image_path, workdir=None):
    """The same reads, each with the middle of the box it came from, so two readers can be joined by place.

    «اتنين بيقروا نفس الصورة، والنتيجة اتحاد الاتنين» - and the join has to be by
    position, because the same name is spelled differently by each pass.
    """
    Image, _unused = _graphic_tools()
    if not TESS or Image is None or 'ara' not in _tess_langs():
        return []
    workdir = workdir or tempfile.mkdtemp(prefix='news-graphic-ar-')
    im = Image.open(image_path).convert('RGB')
    seen, out, pos = set(), [], {}
    for scale, psm in ((2, 11), (2, 6), (3, 11), (3, 6)):
        page = os.path.join(workdir, 'ar-%d-%d.png' % (scale, psm))
        try:
            im.resize((im.width * scale, im.height * scale), Image.LANCZOS).save(page)
            tsv = subprocess.run([TESS, page, '-', '-l', 'ara', '--psm', str(psm), 'tsv'],
                                 capture_output=True, text=True, timeout=120).stdout
        except Exception:
            continue
        _pass = []
        for run in _ar_lines_from_tsv(tsv, scale):
            name = _arabic_name(run['text'])
            if not name:
                continue
            _pass.append(name)
            key = norm(name)
            if key in seen:
                continue
            seen.add(key)
            pos[name] = (run['cx'], run['cy'])
            out.append(name)
        # Owner 2026-12-12 (parent 18:19): one lineup read six names of eleven and another read seventeen of
        # eleven, and neither number says which pass lost the cards. Each pass is printed with what it read, so the
        # next run answers it from its own log instead of a guess: a pass reading 10-11 of 11 means the join is
        # leaking, a pass reading 6-8 means the cards are not being read at all - and those are different fixes.
        print('graphic pass %dx psm %d: %d name(s) read' % (scale, psm, len(_pass)))
    _final = _drop_fragments(out)
    print('graphic passes joined: %d distinct name(s) after the union, %d after dropping fragments'
          % (len(out), len(_final)))
    return [{'ar': n, 'cx': pos[n][0], 'cy': pos[n][1]} for n in _final]


def _drop_fragments(names):
    """Drop a read that is a piece of another read of the same graphic.

    Measured on GOOL53/5791: one pass read «كريم أدييمي» and another read «كريم» off the same circle, so the
    strip would have printed a player and half of him. A name whose every word is inside another accepted name
    is that other name, cut short.
    """
    out = []
    for name in names:
        words = set(name.split())
        if any(words < set(other.split()) for other in names if other != name):
            continue
        out.append(name)
    return out


# The same player is printed in letters the map writes another way: a graphic spells Arda Guler «غولير» and the
# map spells him «أردا جولر». Measured 2026-12-09 on a real lineup card (d_s29/12434): the read of the card's own
# name matched nothing in a map of 3,921 names, and the map's correct spelling did not match either, because ج and
# غ are one letter apart and the card adds a ي. Folding the pair and allowing one letter of slack is what turns a
# read into a name; anything looser invents a player, which is worse than an empty slot.
_MATCH_FOLD = str.maketrans({'ج': 'غ', 'پ': 'ب', 'ڤ': 'ف', 'گ': 'ق', 'ژ': 'ز'})


def _match_words(name):
    """A name as whole normalised words, with the letters two spellings disagree on folded together."""
    import name_match
    return [w.translate(_MATCH_FOLD) for w in name_match.words(name)]


def _one_letter_apart(a, b):
    """True when one word is the other with a single letter added, dropped or written differently."""
    if a == b:
        return True
    if abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        return sum(1 for x, y in zip(a, b) if x != y) == 1
    if len(a) > len(b):
        a, b = b, a
    i = 0
    while i < len(a) and a[i] == b[i]:
        i += 1
    return a[i:] == b[i + 1:]


# The map is 3,921 names and the words of each one are the same on every call, so they are folded once per map
# instead of once per read: a build asks this question for every name on every picture it opens.
_MATCH_INDEX = {}


def _match_index(names_ar):
    """[(arabic, words)] for the map, folded once per map object."""
    cached = _MATCH_INDEX.get(id(names_ar))
    if cached is not None and cached[0] is names_ar:
        return cached[1]
    rows = []
    for row in (names_ar or {}).values():
        ar = ((row or {}).get('ar') or '').strip()
        if not ar:
            continue
        words = _match_words(ar)
        if words:
            rows.append((ar, words))
    _MATCH_INDEX[id(names_ar)] = (names_ar, rows)
    return rows


def match_arabic_name(read, names_ar):
    """(arabic, how) for the one player this Arabic read names, or (None, reason).

    Whole words, never a substring: «غولر» sits inside «غولير» as a substring and inside a longer name as well, so
    every comparison here is word by word. Three answers, in order of how much they claim:
      exact      - the same words after folding hamza, taa marbuta, alef maqsura and the ج/غ pair.
      one-letter - every word the same with one letter of slack, and exactly one map entry fits.
      surname    - the surname is unique in the map and the first name starts the same three letters.
    Anything that fits more than one entry is not a match: two candidates is a guess between two players.
    """
    want = _match_words(read)
    if not want:
        return None, 'empty read'
    exact, close, by_surname = [], [], []
    for ar, have in _match_index(names_ar):
        if have == want:
            exact.append(ar)
            continue
        if len(have) == len(want) and all(_one_letter_apart(a, b) for a, b in zip(want, have)):
            close.append(ar)
            continue
        if len(want) >= 2 and have[-1] == want[-1] and have[0][:3] == want[0][:3]:
            by_surname.append(ar)
    for group, how in ((exact, 'exact'), (close, 'one-letter'), (by_surname, 'surname')):
        found = sorted(set(group))
        if len(found) == 1:
            return found[0], how
    return None, ('%d names fit' % len(set(exact) | set(close) | set(by_surname)) if (exact or close or by_surname)
                  else 'no name in the map')


def _arabic_known(names, names_ar):
    """How many of these Arabic reads name a player the app's map carries.

    Read through match_arabic_name, so a read that is one letter off the map's spelling counts as the player it
    names instead of as an unknown: the count is what gates publishing a lineup read off a picture.
    """
    return sum(1 for name in names or [] if match_arabic_name(name, names_ar)[0])


def graphic_priority(title, text):
    """How likely this picture is the lineup, before any OCR is spent on it.

    «قدّم المرشح اللي فيه ١١ عنصر دائري، أو اللي كابشنه فيه ١١ اسم». The circles cannot
    be counted without OCR, so the caption is what ranks them: the lineup word first, then a caption that lists
    names, then everything else.
    """
    body = text or ''
    score = 0
    if LINEUP_WORD.search(body):
        score += 4
    # a caption that lists a lineup is mostly names: ten words of four letters or more. A headline sentence
    # ("قمة اليوم، سنشاهد متعة قوية جدا واهداف كثيرة") has six, and must not rank as a list.
    if len(re.findall(r'[\u0621-\u064a]{4,}', body)) >= 8:
        score += 2
    if len(body) < GRAPHIC_TITLE_MAX:
        score += 1
    return score


GRAPHIC_MIN_NAMED = 15       # a numberless Latin graphic: this many names the app's map carries, parent-set
PREDICTED_WORD = re.compile(r'متوقع')   # «المتوقعة» - a predicted XI is published, named as predicted


_LATIN_CACHE = {}


def _latin_lines(image_path, workdir=None):
    """The Latin lines on a graphic, by coordinates: (lines, image, pixels, width, height).

    Shared by the two Latin readers - the one that pairs a shirt number to a name and the one that matches the
    name against the app's map - so the same graphic is never OCRd twice for the same two passes. The result is
    kept by path: one attempt writes one picture, and the run is a single process.
    """
    if image_path in _LATIN_CACHE:
        return _LATIN_CACHE[image_path]
    Image, ImageOps = _graphic_tools()
    if not TESS or Image is None:
        return [], None, None, 0, 0
    workdir = workdir or tempfile.mkdtemp(prefix='news-graphic-')
    toks = _ocr_tsv(image_path, 11, workdir) + _ocr_tsv(image_path, 6, workdir)
    im = Image.open(image_path).convert('RGB')
    W, H = im.size
    px = im.load()
    # two passes read the same word twice at slightly different boxes: one word, one entry, the surest read
    best = {}
    for t in toks:
        if not re.search(r'[A-Za-z]{2,}', t['text']) or t['conf'] < 40 or t['h'] > 40:
            continue
        if t['t'] < H * 0.08:
            continue
        key = t['text'].lower()
        if key not in best or t['conf'] > best[key]['conf']:
            best[key] = t
    words = sorted(best.values(), key=lambda t: t['w'] * t['h'], reverse=True)
    kept = []
    for t in words:
        area = max(1, t['w'] * t['h'])
        clash = False
        for k in kept:
            ox = max(0, min(t['l'] + t['w'], k['l'] + k['w']) - max(t['l'], k['l']))
            oy = max(0, min(t['t'] + t['h'], k['t'] + k['h']) - max(t['t'], k['t']))
            if ox * oy > 0.5 * area:
                clash = True
                break
        if not clash:
            kept.append(t)
    rows = {}
    for t in kept:
        rows.setdefault(round(t['t'] / 9), []).append(t)
    groups = []
    for k in sorted(rows):
        line = sorted(rows[k], key=lambda t: t['l'])
        cur = [line[0]]
        for t in line[1:]:
            if t['l'] - (cur[-1]['l'] + cur[-1]['w']) < 25:
                cur.append(t)
            else:
                groups.append(cur)
                cur = [t]
        groups.append(cur)
    lines = []
    for grp in groups:
        text = ' '.join(t['text'] for t in grp).strip()
        if not re.search(r'[a-z]', text) or not re.search(r'[A-Z]', text):
            continue
        box = {'l': min(t['l'] for t in grp), 't': min(t['t'] for t in grp)}
        box['w'] = max(t['l'] + t['w'] for t in grp) - box['l']
        lines.append({'text': text, 'box': box})
    _LATIN_CACHE[image_path] = (lines, im, px, W, H)
    return _LATIN_CACHE[image_path]


def graphic_players(image_path, names_ar, workdir=None):
    """[(number, latin, arabic)] off a lineup graphic, by coordinates - never by reading a line.

    Two page-segmentation passes, because they miss different words (psm 11 reads
    "Gerard Martin" and misses "O'Reilly", psm 6 the other way round), and the boxes are what pair a number to
    the name under it. A name with no circle above it is not a player on the pitch - that is what keeps the
    coaches and the bench list out.
    """
    Image, ImageOps = _graphic_tools()
    if not TESS or Image is None:
        return []
    workdir = workdir or tempfile.mkdtemp(prefix='news-graphic-')
    lines, im, px, W, H = _latin_lines(image_path, workdir)
    out, taken = [], set()
    for line in lines:
        text = line['text']
        if text.lower() in taken:
            continue
        score, pos = _find_disc(px, W, H, line['box'])
        if not pos or score < GRAPHIC_RING_MIN:
            continue
        taken.add(text.lower())
        out.append({'num': _read_digit(im, pos[0], pos[1], workdir),
                    'latin': text, 'ar': player_ar(text, names_ar)})
    return out


def graphic_players_by_name(image_path, names_ar, workdir=None):
    """The lineup on a graphic that prints Latin names and no shirt numbers at all.

    «مطابقة الأسماء بالخريطة بدل الأرقام». Measured on the Marca predicted XI the
    same day: 82 Latin words read, 28 of them names the app's own map carries, and the numbered reader found
    none of them because it wants a shirt-number circle above every name and that graphic has no numbers.
    Measured on the two dense cards of the same hour: 2 and 7 Latin words, 0 names. The map is the test, and
    the bar is fifteen names.
    """
    lines, _im, _px, _W, _H = _latin_lines(image_path, workdir)
    out, taken = [], set()
    for line in lines:
        # the line box is split between its words by how much of the text each one is: two readers are joined by
        # where a name sits, so the Latin side needs a place too, and the line box is the only one it has
        words = re.split(r'\s+', line['text'])
        box = line.get('box') or {}
        left, width = box.get('l', 0), box.get('w', 1) or 1
        total = max(1, sum(len(w) + 1 for w in words))
        run = 0
        for word in words:
            start = run
            run += len(word) + 1
            word = word.strip('.,:;()[]\'"|')
            # a name on these graphics is printed on its own; a word of two letters is an initial, a number or
            # a piece of punctuation that survived the read
            if len(word) < 4 or word.lower() in taken:
                continue
            ar = player_ar(word, names_ar)
            if not ar or ar == word:
                continue
            taken.add(word.lower())
            out.append({'num': '', 'latin': word, 'ar': ar,
                        'cx': left + width * ((start + len(word) / 2.0) / total),
                        'cy': box.get('t', 0) + 10})
    return out


def _name_key(name):
    return ar .fold (name ,form =None ,marks ='',tatweel =False ,lower =False ,keep ='all')


def _merge_lineup(primary, secondary, tol_y=24, tol_x=90):
    """Two readers of one picture, joined by place: the union, and never a name neither of them read.

    «لو اسمين قريبين جدًا في الموضع ومختلفين في الحروف، اختار اللي طلع من الاتنين مع
    بعض، ومتخمّنش». Same place and the same letters is one player with the fuller spelling; same place and
    different letters keeps the primary's read, because choosing between two reads would be a guess.
    """
    out = [dict(p) for p in primary]
    for cand in secondary:
        hit = None
        for cur in out:
            if abs(cur['cy'] - cand['cy']) <= tol_y and abs(cur['cx'] - cand['cx']) <= tol_x:
                hit = cur
                break
        if hit is None:
            out.append(dict(cand))
        elif _name_key(hit['ar']) == _name_key(cand['ar']) and len(cand['ar']) > len(hit['ar']):
            hit['ar'] = cand['ar']
    return [p['ar'] for p in out]


# ---- which team is on which half ---------------------------------------------------------------
# «01382b634042» reached the app as «تشكيلة ريال مدريد» with seven Arsenal players
# in it, because the reader read the whole picture and that picture prints both teams. Measured on it (Marca,
# 775x800): the left half reads 11 Arsenal names and 0 Real Madrid, the right half 8 Real Madrid and 0 Arsenal.
# So the picture is split at the midline and only the half that belongs to the team the caption names is read.
# The top of the picture is the header (the two teams, the stadium, the referee) and the bottom is the bench
# strip: on this picture the header ends at 120px and the bench starts at 689px, and a band from 12% to 86%
# holds the eleven names on the pitch and none of the bench.
GRAPHIC_PITCH_TOP = 0.12
GRAPHIC_PITCH_BOTTOM = 0.86
GRAPHIC_ROSTER_MIN = 6        # the same bar as every other reader: fewer names than this is not a lineup
# The caption is a gate, not an ordering - the lineup word, or six names, or no OCR.
GRAPHIC_CAPTION_NAMES = 6
GRAPHIC_ABSENT_TWO_TEAMS = 'صورة فيها الفريقين — مش متأكد أنهي نص، فمش منشور'
GRAPHIC_ABSENT_LATIN = 'تشكيلة فيها اسم لاتيني مش في القاموس — مش منشورة'
# 2026-12-10: the picture reached the team path and the squad filter read nothing off it. It is a refusal with a
# reason, not a short read: measured on the served file at 11:57Z, 8 of the 10 pictures on this path came back with
# a count of 0 and no reason, and the row shipped as an ordinary post - silence instead of a stated absence.
GRAPHIC_ABSENT_NONE = 'الصورة دخلت مسار الفريق ومفيش ولا اسم من الكشف اتقرأ عليها — مش منشورة'
# 2026-12-10: a read shorter than the bar is the same silence with a number on it. Measured on the same file:
# the team path returns count 0..5 and every one of them shipped with no lineup and no reason. The count is in the
# sentence, so a reader of the row can tell "3 names, stopped early" from "nothing read at all".
GRAPHIC_ABSENT_SHORT = 'اتقرأ %d أسماء بس من الكشف على الصورة — أقل من %d، فالصف مش منشور'
# The one item already on the file with the other team's XI. The re-read below is what
# puts the right eleven under it; this entry only says which line stops advertising a lineup when the re-read
# comes back empty. Delete it once the item has left the window.
LINEUP_WITHDRAWN = {'01382b634042': '2026-12-09'}
LINEUP_SENTENCE = re.compile(r'\s*[-–—]\s*التشكيلة[^:]{0,60}:.*$', re.S)
# «تشكيل/تشكيلة/formation/lineup/XI» - the five words that make a caption a
# lineup caption. GRAPHIC_RETRY_WORD is the older, narrower one and still picks the retry queue.
LINEUP_GATE_WORD = re.compile(r'تشكيل|formation|lineup|\bXI\b', re.IGNORECASE)
TEAM_CANON = None


def _fold_ar(s):
    return ar.fold(s, form='NFKD', marks='', combining=True, lower=False,
                   letters=('\u0623\u0625\u0622\u0671\u0649\u0626\u0624\u0629',
                            '\u0627\u0627\u0627\u0627\u064a\u064a\u0648\u0647'), keep='all')


def load_team_canon(path=None):
    """The team canon: one row per team, with the Arabic and Latin names it is known by."""
    global TEAM_CANON
    if TEAM_CANON is None:
        try:
            with open(path or os.path.join(ROOT, 'team_canon.json'), encoding='utf-8') as f:
                TEAM_CANON = (json.load(f) or {}).get('teams') or []
        except Exception:
            TEAM_CANON = []
    return TEAM_CANON


def teams_in_text(text, canon=None):
    """Every team the text names, in the order it names them, as [(position, entry)]."""
    flat = _fold_ar(text)
    if not flat:
        return []
    hits = []
    for entry in (canon if canon is not None else load_team_canon()):
        for name in (entry.get('names_ar') or []):
            key = _fold_ar(name)
            if len(key) < 4:
                continue
            at = flat.find(key)
            while at != -1:
                hits.append((at, entry))
                at = flat.find(key, at + 1)
    hits.sort(key=lambda h: h[0])
    out, seen = [], set()
    for at, entry in hits:
        if entry.get('cid') in seen:
            continue
        seen.add(entry.get('cid'))
        out.append((at, entry))
    return out


def lineup_owner(caption, canon=None):
    """The team the lineup is for, and the other team the caption names: «التشكيلة المتوقعة ل ريال مدريد».

    The team after the «ل» is the owner - that is the caption saying whose XI this is. With no «ل» the first team
    named is the which is the order these captions use.
    """
    teams = teams_in_text(caption, canon)
    if not teams:
        return None, None
    flat = _fold_ar(caption)
    owner = teams[0][1]
    for at, entry in teams:
        if flat[max(0, at - 3):at].rstrip().endswith('\u0644'):
            owner = entry
            break
    other = None
    for _at, entry in teams:
        if entry.get('cid') != owner.get('cid'):
            other = entry
            break
    return owner, other


def load_team_roster(entry, root=None):
    """The squad a team canon entry points at, from the team blocks the app already carries."""
    if not entry:
        return []
    ids = [str(x) for x in (entry.get('fotmob_ids') or [])]
    cid = entry.get('cid') or ''
    if cid.startswith('ys:') and cid[3:] not in ids:
        ids.append(cid[3:])
    base = root or os.path.join(ROOT, 'team_blocks')
    for tid in ids:
        try:
            with open(os.path.join(base, '%s.json' % tid), encoding='utf-8') as f:
                players = (json.load(f) or {}).get('players') or []
        except Exception:
            continue
        if players:
            return players
    return []


def _roster_index(players):
    return [(_fold_name(p.get('name_latin') or ''), p) for p in (players or []) if p.get('name_latin')]


def roster_match(word, index):
    """The squad member this word names, or None. A surname two players share settles nothing."""
    key = _fold_name(word)
    if len(key) < 4:
        return None
    last = key.split()[-1]
    exact = [p for k, p in index if k.split()[-1:] == [last]]
    if len(exact) == 1:
        return exact[0]
    if exact:
        return None
    surnames = [k.split()[-1] for k, _p in index]
    close = difflib.get_close_matches(last, surnames, n=2, cutoff=0.82)
    if len(close) == 1:
        return [p for k, p in index if k.split()[-1] == close[0]][0]
    return None


def _read_variants(image_path, workdir):
    """The crop as it is, and the same crop flattened to a contrast-stretched grey.

    «٧ من ١١» - Güler, Tchouaméni, Konaté and Mbappé are all in the squad with
    an Arabic name and a number, and the plain read drops the three printed in a lighter colour. Measured on
    the Marca picture: the plain read finds 7 of the 11, the grey one 10, and the two together 11.
    """
    Image, ImageOps = _graphic_tools()
    out = [image_path]
    if Image is None or ImageOps is None:
        return out
    try:
        grey = ImageOps.autocontrast(ImageOps.grayscale(Image.open(image_path).convert('RGB')))
        path = os.path.splitext(image_path)[0] + '_grey.png'
        grey.save(path)
        out.append(path)
    except Exception:
        return out
    return out


def roster_players_in(image_path, index, workdir, height=None):
    """The squad members whose name is printed on this crop, in reading order and once each."""
    if not index:
        return []
    limit = (height or 0) * 0.08
    out, seen = [], set()
    for path in _read_variants(image_path, workdir):
        for t in _ocr_tsv(path, 11, workdir) + _ocr_tsv(path, 6, workdir):
            if t['conf'] < 40 or not re.search(r'[A-Za-z]{4,}', t['text']):
                continue
            if limit and t['h'] > limit:
                continue
            player = roster_match(t['text'], index)
            if not player or player.get('name_latin') in seen:
                continue
            seen.add(player.get('name_latin'))
            out.append({'latin': player.get('name_latin'), 'ar': player.get('name_ar') or '',
                        'num': player.get('shirt_number'), 'top': t['t']})
    return out


def header_sides(image_path, workdir, teams):
    """Which team the picture prints on its left and which on its right, from the strip above the pitch.

    «ARSENAL - R. MADRID» is the header on the picture that started this: the team on the left of that line is
    the team on the left of the picture. Nothing is decided here when the line cannot be read.
    """
    Image, _unused = _graphic_tools()
    if Image is None:
        return None, None
    im = Image.open(image_path).convert('RGB')
    W, H = im.size
    strip = os.path.join(workdir, 'header.jpg')
    im.crop((0, 0, W, max(1, int(H * 0.20)))).save(strip, quality=95)
    toks = [t for t in (_ocr_tsv(strip, 11, workdir) + _ocr_tsv(strip, 6, workdir))
            if re.search(r'[A-Za-z]{3,}', t['text']) and t['conf'] >= 40]
    rows = {}
    for t in toks:
        rows.setdefault(round(t['t'] / 12), []).append(t)
    line = None
    for key in sorted(rows):
        words = [t for t in rows[key] if re.search(r'[A-Za-z]{4,}', t['text'])]
        if len(words) >= 2:
            line = words
            break
    if not line:
        return None, None
    found = {}
    for t in line:
        token = _fold_name(t['text'])
        if len(token) < 4:
            continue
        for entry in teams:
            if not entry or entry.get('cid') in found:
                continue
            words = {w for name in (entry.get('names_latin') or [])
                     for w in _fold_name(name).split() if len(w) >= 4}
            if token in words:
                found[entry.get('cid')] = (t['l'], entry)
    if len(found) < 2:
        return None, None
    order = sorted(found.values(), key=lambda x: x[0])
    return order[0][1], order[-1][1]


def lineup_caption(text):
    """Whether a caption promises a lineup at all - the gate before a single OCR pass is spent."""
    body = text or ''
    if LINEUP_GATE_WORD.search(body):
        return True
    return len(re.findall(r'[\u0621-\u064a]{4,}', body)) >= GRAPHIC_CAPTION_NAMES


def _lineup_verdict(names, team):
    """One team's read as lines the ticker can print, or the reason it is not published."""
    read = [n['ar'] for n in names][:24]
    if len(names) < GRAPHIC_ROSTER_MIN:
        return {'blocked': True, 'reason': GRAPHIC_ABSENT_NONE if not names
                else GRAPHIC_ABSENT_SHORT % (len(names), GRAPHIC_ROSTER_MIN),
                'team': team, 'count': len(names), 'read': read}
    latin = [n for n in names if not n['ar'] or re.search(r'[A-Za-z]', n['ar'])]
    if latin:
        return {'blocked': True, 'reason': GRAPHIC_ABSENT_LATIN, 'team': team, 'count': len(names), 'read': read}
    lineup = ['%s (%s)' % (n['ar'], n['num']) if n.get('num') else n['ar'] for n in names]
    return {'lineup': lineup, 'team': team, 'count': len(names), 'read': read}


def graphic_lineup_by_team(path, caption, workdir):
    """The lineup off the half that belongs to the team the caption names.

    {} when the caption names no team this build can put a squad to - the caller then falls back to the readers
    that read the whole picture. Otherwise the verdict is final: a lineup, or 'blocked' with the 'reason' the
    caller writes beside the item when the picture cannot be attributed to one team.
    """
    owner, other = lineup_owner(caption)
    if not owner:
        return {}
    roster = load_team_roster(owner)
    if len(roster) < GRAPHIC_ROSTER_MIN:
        return {}
    index = _roster_index(roster)
    other_index = _roster_index(load_team_roster(other)) if other else []
    Image, _unused = _graphic_tools()
    if Image is None:
        return {}
    try:
        im = Image.open(path).convert('RGB')
        W, H = im.size
        top, bottom = int(H * GRAPHIC_PITCH_TOP), int(H * GRAPHIC_PITCH_BOTTOM)
        crops = {}
        # lossless, because the grey variant is built off this file and a re-encode costs a name: measured
        # on the Marca picture, the same crop at quality 95 loses Mbappe on the grey pass
        for side, (x0, x1) in (('left', (0, W // 2)), ('right', (W // 2, W))):
            crop = os.path.join(workdir, 'half_%s.png' % side)
            im.crop((x0, top, x1, bottom)).save(crop)
            crops[side] = crop
        whole = os.path.join(workdir, 'pitch.png')
        im.crop((0, top, W, bottom)).save(whole)
    except Exception:
        # a picture this reader cannot open is the caller's business: it counts the error, and the readers
        # that read the whole file get their turn, which is where a broken download already ends up
        return {}
    team = owner.get('cid')
    mine = {side: roster_players_in(crop, index, workdir, H) for side, crop in crops.items()}
    theirs = {side: roster_players_in(crop, other_index, workdir, H) for side, crop in crops.items()}
    if not other_index or not any(theirs.values()):
        # one team on the picture: the whole pitch is that team's, and the squad is the filter that says so
        return _lineup_verdict(roster_players_in(whole, index, workdir, H), team)
    sides = [side for side in ('left', 'right') if mine.get(side)]
    if len(sides) != 1:
        # this team's squad is on both halves, or on neither: the picture cannot be split by team
        return {'blocked': True, 'reason': GRAPHIC_ABSENT_TWO_TEAMS, 'team': team,
                'count': sum(len(v) for v in mine.values())}
    side = sides[0]
    if theirs.get(side):
        return {'blocked': True, 'reason': GRAPHIC_ABSENT_TWO_TEAMS, 'team': team, 'count': len(mine[side])}
    left_team, right_team = header_sides(path, workdir, [owner, other])
    picked = left_team if side == 'left' else right_team
    if picked is not None and picked.get('cid') != team:
        # the header and the squads disagree about which half this team is on
        return {'blocked': True, 'reason': GRAPHIC_ABSENT_TWO_TEAMS, 'team': team, 'count': len(mine[side])}
    return _lineup_verdict(mine[side], team)


class Lineup(list):
    """The names, and with them which team they are and why there are none.

    The reader has to say which team it read, and the caller has to be able to
    tell a picture that is not a lineup from a picture it refused to attribute. Both ride on the list
    itself, so the signature every existing caller and test double uses stays as it was.
    """

    def __init__(self, names=(), team=None, reason=None):
        list.__init__(self, names)
        self.team = team
        self.reason = reason


def _no_latin(lineup):
    """A lineup carrying a Latin name is a lineup with a name nobody checked: the whole line goes, not the name.

    «لو الاسم مش في names_ar ومش عربي، الآيتم يتشال منه التشكيلة كلها».
    """
    for name in lineup or []:
        text = re.sub(r'\s*\(\d+\)\s*$', '', name or '')
        if text and re.search(r'[A-Za-z]', text):
            return Lineup(reason=GRAPHIC_ABSENT_LATIN)
    return Lineup(lineup)


def withdraw_unattributed_lineups(carried):
    """Lineups written before the reader knew which team it was reading are withdrawn, and freed to be read again.

    «01382b634042» shipped as «تشكيلة ريال مدريد» with seven Arsenal players in it. A
    lineup with no team on it cannot be trusted and cannot be left on the screen, and the only way the same
    picture gets a second chance is for the retry mark to come off with it.
    """
    n = 0
    for it in (carried or []):
        if not it.get('lineup_ar') or it.get('lineup_team'):
            continue
        it.pop('lineup_ar', None)
        it.pop('graphic_retry_at', None)
        body = LINEUP_SENTENCE.sub('', it.get('body_ar') or '').strip()
        if body:
            it['body_ar'] = body
        else:
            it.pop('body_ar', None)
        n += 1
    return n


def drop_lineup_word(title):
    """The lineup word out of a line that is carrying no lineup."""
    t = re.sub(r'\s*التشكيلة(?:\s+المتوقعة)?\s*', ' ', title or '')
    t = re.sub(r'\s+ل\s+', ' ', t)
    t = re.sub(r'\s{2,}', ' ', t).strip(' ،-–')
    return cap_title(t) if t and t != (title or '') else (title or '')


def graphic_lineup(post, names_ar, counter=None, caption=None, reads_path=None):
    """The lineup inside a post's picture, as lines the ticker can print, or [] when there is nothing to read.

    The Arabic names come from the app's map and a name the map does not carry is
    printed as the graphic spelled it, Latin - a made-up transliteration is worse than a correct Latin one.

    2026-12-10: `reads_path` is the file the read is kept in, and it defaults to the published one. It is not called
    `path` because this function already has a `path` - the downloaded picture - and a parameter that is silently
    overwritten a few lines in is worse than no parameter. A caller that reads a fixture passes its own file, so a
    test can no longer write a row into `pipeline/graphic_reads.json`.
    """
    c = counter if counter is not None else {}
    if not TESS or _graphic_tools()[0] is None:
        c['skipped_no_tool'] = c.get('skipped_no_tool', 0) + 1
        return []
    c['attempted'] = c.get('attempted', 0) + 1
    workdir = tempfile.mkdtemp(prefix='news-graphic-')
    try:
        url = post_image_url(get('https://t.me/%s?embed=1' % post))
        if not url:
            c['no_image'] = c.get('no_image', 0) + 1
            return []
        path = os.path.join(workdir, 'post.jpg')
        blob = get_bytes(url)
        image_sha = hashlib.sha256(blob).hexdigest()
        with open(path, 'wb') as f:
            f.write(blob)
        # A picture that prints both teams is split at the midline, and only the
        # half that belongs to the team the caption names is read. The squad is the filter as well as the
        # side, so a name from the other team cannot reach the line even when the split is wrong.
        by_team = graphic_lineup_by_team(path, caption or '', workdir)
        if by_team:
            c.setdefault('tried', []).append({'post': post, 'image': url, 'team': by_team.get('team'),
                                              'roster': by_team.get('count')})
            if by_team.get('lineup'):
                c['team_lineups'] = c.get('team_lineups', 0) + 1
                c['team_players'] = c.get('team_players', 0) + len(by_team['lineup'])
                return Lineup(by_team['lineup'], team=by_team.get('team'))
            graphic_reads_append({'at': dt.datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ'), 'post': post,
                                  'image': url, 'image_sha': image_sha, 'caption': (caption or '')[:400],
                                  # 2026-12-10: the names this path did read, not a hand-written empty list. The
                                  # line used to say "read nothing" for a branch that never stored what it read.
                                  'read_ar': by_team.get('read') or [], 'read_latin': [],
                                  'named': 0, 'arabic_mapped': 0,
                                  'team': by_team.get('team'), 'roster': by_team.get('count'),
                                  'reason': by_team.get('reason') or 'team read only'}, path=reads_path)
            if by_team.get('reason'):
                # 2026-12-10: a short read carries a reason now, so the counter and the sentence say the same
                # thing - team_short counts the short reads, absent counts every refusal.
                if by_team.get('count'):
                    c['team_short'] = c.get('team_short', 0) + 1
                c['absent'] = c.get('absent', 0) + 1
                return Lineup(reason=by_team['reason'])
            # unreachable: every blocked path above now carries a reason, so this branch never runs
            c['team_short'] = c.get('team_short', 0) + 1
            return Lineup()
        players = graphic_players(path, names_ar, workdir)
        # Two more readers for the graphics the numbered one cannot read, and both
        # only where the caption says the picture is a lineup. The Latin-by-name reader runs first because it
        # costs the same two English passes already paid for; the Arabic one is four more passes, so it is asked
        # for only when the names did not settle it.
        named, arabic = [], []
        if len(players) < GRAPHIC_MIN_PLAYERS and LINEUP_WORD.search(caption or ''):
            named = graphic_players_by_name(path, names_ar, workdir)
            # «اتنين بيقروا نفس الصورة، والنتيجة اتحاد الاتنين». Each reader misses a
            # different name off the same pitch - measured on GOOL53/5791, the runner read the one the local pass
            # did not and the other way round - so both run on every lineup caption and the union is published.
            arabic = graphic_players_ar_pos(path, workdir)
        # «لكل صورة - الـURL اللي اتسحب وعدد الكلمات». Measured locally the numbered
        # reader took 19 players off the Marca graphic while the runner took under six, and there are two
        # suspects: the embed page hands over the post's FIRST picture, and the runner's tesseract may read less.
        # This line tells the two apart on the first build instead of another guess.
        try:
            words = len(_latin_lines(path, workdir)[0])
        except Exception:
            words = 0
        # The Arabic count names the post. Without it the one lineup a run read could
        # only be guessed at from the captions; with it the line says which picture it came off.
        mapped = _arabic_known([p['ar'] for p in arabic], names_ar) if arabic else 0
        c.setdefault('tried', []).append({'post': post, 'image': url, 'words': words,
                                          'latin_players': len(players), 'named': len(named),
                                          'arabic': len(arabic), 'arabic_mapped': mapped})
        # the run's own totals, kept as they are computed: the `tried` list is a sample a reader can look at, not
        # a place to add up from, and the status file needs one number per build rather than a list
        c['named_total'] = c.get('named_total', 0) + len(named)
        c['arabic_mapped_total'] = c.get('arabic_mapped_total', 0) + mapped
        graphic_reads_append({'at': dt.datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ'), 'post': post,
                              'image': url, 'image_sha': image_sha, 'caption': (caption or '')[:400],
                              'read_ar': [p['ar'] for p in arabic][:24],
                              'read_latin': [p['latin'] for p in named][:24],
                              'named': len(named), 'arabic_mapped': mapped,
                              # 2026-12-10: `players` was this number under a name that reads like the outcome, and
                              # it is the numbered Latin reader's count, written before the Arabic fallback and
                              # before every gate. A reader saw 0 and inferred a gate that does not exist. The name
                              # now says which reader it is; whether a lineup published is in the build counters
                              # (arabic_lineups, named_lineups, team_lineups), not here.
                              'latin_players': len(players)},
                             path=reads_path)
    except Exception:
        c['errors'] = c.get('errors', 0) + 1
        return []
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
    if len(players) < GRAPHIC_MIN_PLAYERS:
        if len(named) >= GRAPHIC_MIN_NAMED:
            c['named_lineups'] = c.get('named_lineups', 0) + 1
            c['named_players'] = c.get('named_players', 0) + len(named)
            return _no_latin([p['ar'] for p in named])
        mapped = _arabic_known([p['ar'] for p in arabic], names_ar)
        if len(arabic) >= GRAPHIC_ARABIC_MIN and mapped >= GRAPHIC_ARABIC_MAPPED:
            lineup = _merge_lineup(arabic, named)
            c['arabic_lineups'] = c.get('arabic_lineups', 0) + 1
            c['arabic_names'] = c.get('arabic_names', 0) + len(arabic)
            c['arabic_mapped'] = c.get('arabic_mapped', 0) + mapped
            if len(lineup) > len(arabic):
                c['unioned'] = c.get('unioned', 0) + len(lineup) - len(arabic)
            return _no_latin(lineup)
        if arabic:
            c['arabic_weak'] = c.get('arabic_weak', 0) + 1
        c['too_few'] = c.get('too_few', 0) + 1
        return []
    c['players'] = c.get('players', 0) + len(players)
    numbers = sum(1 for p in players if p['num'])
    mapped = sum(1 for p in players if p['ar'] != p['latin'])
    c['numbers'] = c.get('numbers', 0) + numbers
    c['mapped_ar'] = c.get('mapped_ar', 0) + mapped
    if numbers < GRAPHIC_MIN_NUMBERS and mapped < GRAPHIC_MIN_MAPPED:
        c['weak'] = c.get('weak', 0) + 1
        return []
    return _no_latin(['%s (%d)' % (p['ar'], p['num']) if p['num'] else p['ar'] for p in players])


# "مباراة X و Y" is a match page, not a headline. Measured 2026-12-08 on the served
# file: five yallakora rows were exactly that, and the row's own <title> is that short at the source - nothing was
# cut. The rule is deliberately narrow: it fires only when the title OPENS with "مباراة" and carries the " و "
# between the two sides early on, so a headline that merely mentions a match is untouched.
FIXTURE_ROW = re.compile(r'^\u0645\u0628\u0627\u0631\u0627\u0629\s+[^\s]+(?:\s+[^\s]+){0,4}\s+\u0648\s+')


def is_fixture_row(title):
    """Whether this title is a fixture listing ("مباراة سانت اندرو و فالنسيا") rather than a report."""
    t = (title or '').strip()
    return bool(FIXTURE_ROW.match(t)) and len(t) < 70


# The channel's own name card ("°» الـ CHTV") survives the tag and the Latin strip as a
# bare "ال" glued to the front of the story. Measured on RealMadRIdArabic18 2026-12-08: three served headlines
# opened with it ("ال ريال مدريد يُتابع…"). Arabic has no standalone "ال", so a leading one is a leftover.
LEFTOVER_AL = re.compile(r'^\u0627\u0644[\u0640]*\s+')
# The same name card leaves the outlet in front of the story in two more shapes -
# "ال:" is AS: and "الاس،" is AS،. Measured on the served file at 09:10:30Z: 3 of 117 lines began that way and
# removing it emptied none of them. A separator is what makes it a byline, so a word that merely starts with
# those letters (الاسطورة، اسبانيا) is left alone.
LEFTOVER_BYLINE = re.compile(
    r'^\s*(?:\u0627\u0644\s*[:\uff1a]'
    r'|(?:\u0627\u0644\u0627\u0633|\u0627\u0644\u0623\u0633|\u0623\u0633|AS|As)\s*[\u060c,:\uff1a\-\u2013])\s*')


def cap_title(title):
    """One line, cut at a clause boundary when it has to end early - never mid-word and never on a connector.

    The six lines that reached the screen ended on مع, في, وهي - each one a complete
    word and each one leaving the sentence hanging. A cut now takes the last clause boundary inside the limit
    when there is one worth keeping, otherwise the last word boundary, and then drops any connector it landed
    on, so a capped line still reads as Arabic.
    """
    text = (title or '').strip()
    if len(text) <= TITLE_MAX:
        return text
    cut = text[:TITLE_MAX - 3]  # the three dots are part of the line, not an extra
    boundary = max(cut.rfind(m) for m in CLAUSE_MARKS)
    if boundary > TITLE_MAX // 2:
        cut = cut[:boundary]
    else:
        space = cut.rfind(' ')
        if space > TITLE_MAX // 2:
            cut = cut[:space]
    cut = cut.rstrip(' ،,.:؛"«»')
    for _ in range(4):
        words = cut.split()
        if len(words) < 3 or words[-1] not in DANGLING:
            break
        cut = ' '.join(words[:-1]).rstrip(' ،,.:؛"«»')
    return cut + '...'


def headline(text):
    """One line from the post, in the post's own words.

    The data carries the real value, so nothing here paraphrases or shortens what the source
    actually said.

    This used to claim the line was never cut for length while the code cut it at
    TITLE_MAX on the way out - a comment describing a different function is a trap for whoever reads it next.
    The line IS capped, at TITLE_MAX characters, by cap_title() at the end of this function, and cap_title cuts
    at a clause boundary and never on a connector, so a capped line still reads as Arabic.

    A bilingual post is served in its Arabic. The Arabic line the channel wrote is
    the source speaking, and paraphrasing a source that already spoke our language is never right. A post
    with no Arabic anywhere has no headline here yet: translation is a later step, not a silent English line.
    """
    lines = [re.sub(r'^[\s|\u2022\-\u2013\u2014#*]+', '', l).strip() for l in (text or '').split('\n')]
    lines = [l for l in lines if l]
    arabic = [a for a in (arabic_run(l) for l in lines) if a]
    if not arabic:
        return ''
    title = arabic[0]
    for extra in arabic[1:]:
        if len(title) >= 30 and not title.endswith((':', '\u060c')):
            break
        title = (title + ' ' + extra).strip()
    title = ' '.join(title.split())
    # The label usually sits on its own line with its pipe, and the story starts on the next
    # line. _drop_decoration_head cannot strip it there, because the line it is looking at has no story after the
    # pipe to keep, so the joined line goes through it once more.
    title = _drop_decoration_head(title)
    cleaned = strip_teasers(title)
    if cleaned != title and not reads_as_sentence(cleaned):
        return ''
    line = drop_empty_brackets(safe_separators(latin_clean(strip_video_tag(cleaned))[0]))
    # The name card left "ال" glued to the front of the story - see LEFTOVER_AL.
    line = LEFTOVER_AL.sub('', line).strip()
    line = LEFTOVER_BYLINE.sub('', line).strip()
    if not line:
        return ''
    return cap_title(line)


# Matching a sport word as a substring let a maritime-port story into the ticker
# because "يستهدف" contains "هدف". Arabic attaches its prepositions to the front of a word, so the test is a
# word boundary plus the prefixes allowed to ride along - و، ب، ل، ف، ك and their ال forms - and nothing else.
SPORT_PREFIXES = ('', 'ال', 'و', 'وال', 'ف', 'فال', 'ب', 'بال', 'ل', 'لل', 'ك', 'كال')
# the second condition for a general desk: a sport word alone is not enough, the line must also say what kind
# of story it is - a competition, a club, a squad, a ground. A general paper's front page carries "هدف" and
# "لاعب" in sentences that have nothing to do with sport.
SPORT_CONTEXT = ('مباراة', 'مباريات', 'الدوري', 'دوري', 'كأس', 'كاس', 'بطولة', 'نادي', 'فريق', 'منتخب',
                 'لاعب', 'لاعبين', 'مدرب', 'ملعب', 'جولة', 'تصفيات', 'أبطال', 'تشكيل', 'تشكيلة',
                 'ميركاتو', 'انتقال', 'إصابة', 'الليغا', 'البريميرليغ', 'الهدافين', 'الترتيب',
                 'مونديال', 'العالم', 'الناشئين', 'الأولمبياد', 'أولمبياد')


# Injury words are sport words - a squad loses a player to injury every day - but on a general desk they are
# also how a casualty story reads. So injury alone is not context: it needs a second signal, or a non-sport
# event in the line kills it. The event list lives in data/news_nonsport_events.json so it grows without a
# code change.
INJURY_CONTEXT = ('إصابة',)


def _load_nonsport_events():
    """The non-sport event words, read from data/news_nonsport_events.json, or empty if the file is missing."""
    path = os.path.join(ROOT, 'data', 'news_nonsport_events.json')
    try:
        with open(path, encoding='utf-8') as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return ()
    rows = data.get('events') if isinstance(data, dict) else data
    return tuple(str(x).strip() for x in (rows or []) if str(x).strip())


NONSPORT_EVENTS = _load_nonsport_events()

# The word lists above are only as good as the desk's spelling of them. Matching the
# raw text passed "دوري" and failed "دورى" on the same headline, because SPORT holds one spelling and the desk
# wrote the other. That is a coincidence, not a filter. Arabic is folded to one spelling per letter before any
# match - hamza forms to alef, alef maqsura to ya, taa marbuta to ha, diacritics and tatweel dropped - which is
# the same fold norm() already uses.
_AR_FOLD = str.maketrans({'أ': 'ا', 'إ': 'ا', 'آ': 'ا', 'ى': 'ي', 'ة': 'ه'})


def _fold_ar(text):
    """Arabic with its letter variants folded, so a word list does not depend on how a desk spells a word."""
    return _DIACRITIC.sub('', (text or '')).replace(TATWEEL, '').translate(_AR_FOLD)


# A result written as a scoreline is a sport fact with no sport word in it -
# "فوز الأهلي على اسكو دي كارا 2-0" contains nothing from SPORT. Strict on purpose: two numbers with a dash
# between them, a boundary on both sides so a date or a longer number cannot match, and both sides a football
# score rather than any pair of digits.
SCORELINE = re.compile(r'(?<![\d\u2013\u2014-])(\d{1,2})\s*[-\u2013\u2014]\s*(\d{1,2})(?![\d\u2013\u2014-])')
# a version or an update is the one place two numbers and a dash read as something other than a result
SCORELINE_GUARD = ('الإصدار', 'إصدار', 'النسخة', 'نسخة', 'تحديث')

# An Egyptian desk names the club, not the sport. Narrow on purpose - the names
# that are a club and nothing else in a headline. The ambiguous ones (الاتحاد، الهلال، النصر، الرجاء، المصري)
# are deliberately absent: those lines almost always carry a word from SPORT as well, and a word that is also a
# bank, a union or a crescent is not worth the false positives.
# The list held sixteen Egyptian clubs, so the strict test could not see a European
# club at all and filed real football as "not sport" - a Barcelona academy story had no club, no competition, no
# score and no action word, so football failed a football launcher's gate. Every name below was read in a headline
# from these desks on 2026-12-09 (24h window); nothing here came from memory. Left out on purpose, measured the
# same hour: 'الاتحاد' alone appears in general rows as "الاتحاد الدولي للنقل الجوي" and "الاتحاد الأوروبي",
# 'النصر' is the ordinary word for victory in politics rows, and 'الرجاء' is the ordinary word for please. A bare
# common word in this list publishes politics onto a football launcher.
CLUBS = ('الأهلي', 'الزمالك', 'بيراميدز', 'الإسماعيلي', 'سموحة', 'إنبي', 'فاركو', 'الجونة', 'المقاولون',
         'طلائع الجيش', 'حرس الحدود', 'المصري البورسعيدي', 'الاتحاد السكندري', 'غزل المحلة',
         'بلدية المحلة', 'مودرن سبورت',
         'ريال مدريد', 'برشلونة', 'أتلتيكو مدريد', 'أتلتيكو', 'إنتر ميلان', 'إنتر', 'ميلان',
         'توتنهام', 'مانشستر سيتي', 'مانشستر يونايتد', 'أرسنال', 'بايرن', 'دورتموند', 'نابولي',
         'باريس سان جيرمان', 'الهلال', 'كييفو', 'نيوكاسل', 'أستون فيلا', 'لايبزيغ', 'بيتيس',
         'فياريال', 'سبورتنج')
# "البنك الأهلي" is a bank before it is a club, and it sits on the same front page as the football. "شارع
# الزمالك" is a street in Cairo before it is a club, and it turned up on the live shorouknews feed inside
# a story about Ismail Yassin's granddaughter - the one false positive the club list produced when it
# was measured across all fifteen desks.
CLUB_GUARD = ('بنك الأهلي', 'الأهلي المصري', 'شارع الزمالك', 'حي الزمالك', 'منطقة الزمالك',
              'جزيرة الزمالك', 'الهلال الأحمر')


def _scoreline(t):
    """A result written as a scoreline, when the line is not talking about a version or an update.

    An Arabic letter is required in the line as well. A win-loss record - "woeful
    1-11 start" - and a football score are the same characters, and the one thing that tells them apart in our
    feeds is that an Arabic desk writes Arabic. If that ever costs a genuinely all-Latin headline on an Arabic
    desk, that headline is not what belongs on the screen anyway.
    """
    if not re.search(r'[\u0600-\u06ff]', t or ''):
        return False
    folded = _fold_ar(t)
    if any(_fold_ar(g) in folded for g in SCORELINE_GUARD):
        return False
    for m in SCORELINE.finditer(t or ''):
        if int(m.group(1)) <= 20 and int(m.group(2)) <= 20:
            return True
    return False


def _club(t):
    """A club name in the line, with the bank that shares one club's name removed first."""
    t = t or ''
    for g in CLUB_GUARD:
        t = t.replace(g, ' ')
    return any(_sport_word(t, c) for c in CLUBS)


def _sport_word(t, word):
    """Whether the text says this word, with only a preposition allowed in front and a boundary behind."""
    pre = '|'.join(re.escape(_fold_ar(p)) for p in SPORT_PREFIXES)
    return re.search(r'(?<![\u0600-\u06ff])(?:%s)%s(?![\u0600-\u06ff])'
                     % (pre, re.escape(_fold_ar(word))), _fold_ar(t)) is not None


# A general desk must carry a POSITIVE sport signal, not merely escape the
# exclusions. "تشكيل الحكومة الجديدة" escaped everything - تشكيل is a sport word (a line-up) and a context word
# (a squad), so a Netanyahu headline satisfied both old conditions and reached a football launcher's screen.
# A general desk now publishes only when the line names a club, a competition, a player, a scoreline, or a
# football action. The signal does the work; the exclusion below is the second line.
COMPETITIONS = ('الدوري', 'دوري', 'كأس', 'كاس', 'بطولة', 'البطولة', 'أبطال', 'الكونفدرالية', 'تصفيات',
                'مونديال', 'الليغا', 'البريميرليغ', 'الهدافين', 'الترتيب', 'ميركاتو', 'الميركاتو', 'كلاسيكو',
                'أولمبياد', 'الأولمبياد')
# words that happen on a pitch. تشكيل is deliberately NOT here: it is a line-up in a stadium and a cabinet in
# a palace, and it was the word that let a politics story through.
FOOTBALL_ACTIONS = ('مباراة', 'مباريات', 'مواجهة', 'مواجهات', 'هدف', 'أهداف', 'هدفين', 'هاتريك', 'فوز',
                    'يفوز', 'خسارة', 'يخسر', 'تعادل', 'يتعادل', 'انتقال', 'انتقالات', 'تعاقد', 'تعاقدات',
                    'تجديد', 'إصابة', 'مدرب', 'استبعاد', 'إيقاف', 'إقالة', 'صفقة', 'صفقات', 'احتراف',
                    'ركلة', 'حكم', 'حكام', 'ملعب', 'لاعب', 'لاعبين', 'منتخب', 'فريق', 'نادي', 'تشكيلة',
                    'جولة', 'الناشئين', 'الناشئات', 'معسكر', 'تدريبات', 'مران')
# The backstop. State words, not country names - a country appears in a real match
# report and excluding on it would cost real rows. Matched with a word boundary like the sport words, so a name
# that merely contains the letters does not trip it.
POLITICS = ('حكومة', 'الحكومة', 'وزير', 'وزارة', 'الوزراء', 'برلمان', 'البرلمان', 'انتخابات', 'الانتخابات',
            'عقوبات', 'جيش', 'الجيش', 'قوات', 'ميليشيا', 'حرب', 'الحرب', 'غارة', 'غارات', 'قصف', 'سفارة',
            'سفير', 'الخارجية', 'الأمم المتحدة', 'مجلس الأمن', 'نتنياهو', 'ترامب', 'بوتين', 'الحوثي',
            'الحوثيين', 'حماس', 'حزب الله', 'الرئيس الأمريكي', 'رئيس الوزراء', 'رئيس الجمهورية')


def _politics(t):
    """A state or politics word in the line."""
    return any(_sport_word(t, w) for w in POLITICS)


def is_sport(text, strict=False):
    """Whether this line is sport. strict: a general desk, which needs a positive signal, not just an escape."""
    t = text or ''
    folded = _fold_ar(t)
    if any(_fold_ar(w) in folded for w in NOT_SPORT):
        return False
    score = _scoreline(t)
    club = _club(t)
    competition = any(_sport_word(t, w) for w in COMPETITIONS)
    # a club or a competition outranks the politics backstop: "طلائع الجيش" is a club, "الجيش" is an army
    if _politics(t) and not (club or competition):
        return False
    action = any(_sport_word(t, w) for w in FOOTBALL_ACTIONS)
    if not (score or club or competition or action or any(_sport_word(t, w) for w in SPORT)):
        return False
    if strict:
        if not (score or club or competition or action):
            return False
        # a casualty story that happens to use a football word: only a club, a competition or a result saves it
        if any(_fold_ar(e) in folded for e in NONSPORT_EVENTS) and not (club or competition or score):
            return False
        return True
    return True


def _parse_pubdate(pub):
    """A feed's own date stamp as UTC, or None.

    RFC 822 is the standard and most desks send it. Youm7 sends an Arabic sentence - "الإثنين، 07 ديسمبر 2026
    06:00 م" - and a desk that dates its feed in Arabic is still a desk with dated items, so it is read here
    rather than thrown away as undated.
    """
    from email.utils import parsedate_to_datetime
    pub = (pub or '').strip()
    if not pub:
        return None
    try:
        when = parsedate_to_datetime(pub)
        if when is not None:
            if when.tzinfo is None:
                when = when.replace(tzinfo=dt.timezone.utc)
            return when.astimezone(dt.timezone.utc)
    except (TypeError, ValueError):
        pass
    # The desks we carry date their feeds in three shapes - RFC 822 with GMT, RFC 822
    # with a numeric offset, and Youm7's Arabic sentence - and the two branches around this one read all three.
    # Anahar sends a fourth: ISO 8601 with an offset, "2026-12-08T05:50:00+02:00", which parsedate_to_datetime
    # refuses and which fell through the Arabic pattern as well. A live desk with nine fresh sport items built
    # zero rows and reported itself as an empty feed, which is the same silent empty that cost us elwatannews.
    # One test per shape is pinned in tests/test_build_news_ticker.py (class FeedDateFormats), so a desk that
    # starts sending a fifth shape is caught by a test rather than by a desk going quietly to zero.
    if re.match(r'^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}', pub):
        try:
            when = dt.datetime.fromisoformat(pub.replace('Z', '+00:00'))
        except ValueError:
            when = None
        if when is not None:
            if when.tzinfo is None:
                when = when.replace(tzinfo=dt.timezone.utc)
            return when.astimezone(dt.timezone.utc)
    # 2026-12-10: masrawy dates its feed "12/10/2026 12:30:31 PM" - a twelve-hour clock with an English meridiem,
    # and the month before the day. None of the branches above read it, so the desk answered 200 with ten items,
    # built zero rows, and its own feed row said "none had a readable date".
    # The order is measured, not assumed: read day-first, the newest of those ten items lands on 2026-10-12, two
    # months old, and the whole feed is a quiet October; read month-first it lands on the day it was fetched, and
    # every item falls inside the hour before the build. A wrong order here does not fail - it publishes an old
    # story as current - so the reading that puts the feed on the clock is the one written down.
    m = re.match(r'^(\d{1,2})/(\d{1,2})/(\d{4})\s+(\d{1,2}):(\d{2})(?::(\d{2}))?\s*([AaPp][Mm])$', pub)
    if m:
        hour = int(m.group(4)) % 12
        if m.group(7).upper() == 'PM':
            hour += 12
        try:
            local = dt.datetime(int(m.group(3)), int(m.group(1)), int(m.group(2)), hour,
                                int(m.group(5)), int(m.group(6) or 0))
        except ValueError:
            return None
        return local.replace(tzinfo=dt.timezone(dt.timedelta(hours=2))).astimezone(dt.timezone.utc)
    m = re.search(r'(\d{1,2})\s+(\S+)\s+(\d{4})\s+(\d{1,2}):(\d{2})\s*([\u0645\u0635])?', pub)
    if not m:
        return None
    month = AR_MONTHS.get(_bare(m.group(2)).strip('،,'))
    if not month:
        return None
    hour = int(m.group(4))
    if m.group(6) == '\u0645' and hour < 12:
        hour += 12
    elif m.group(6) == '\u0635' and hour == 12:
        hour = 0
    try:
        local = dt.datetime(int(m.group(3)), month, int(m.group(1)), hour, int(m.group(5)))
    except ValueError:
        return None
    try:
        from zoneinfo import ZoneInfo
        return local.replace(tzinfo=ZoneInfo('Africa/Cairo')).astimezone(dt.timezone.utc)
    except Exception:  # noqa: BLE001 - no tzdata: Egypt is +02:00 in the window this file covers
        return local.replace(tzinfo=dt.timezone(dt.timedelta(hours=2))).astimezone(dt.timezone.utc)


AR_MONTHS = {'يناير': 1, 'فبراير': 2, 'مارس': 3, 'ابريل': 4, 'أبريل': 4, 'مايو': 5, 'يونيو': 6,
             'يوليو': 7, 'اغسطس': 8, 'أغسطس': 8, 'سبتمبر': 9, 'اكتوبر': 10, 'أكتوبر': 10,
             'نوفمبر': 11, 'ديسمبر': 12}


def date_shape(pub):
    """A pubDate's shape with every digit replaced by 9, so a desk's format can be named in a health row.

    A desk that dates its feed in a shape we cannot read used to look exactly like a
    desk that published nothing. The shape is what tells the two apart in the log.
    """
    return re.sub(r'\d', '9', (pub or '').strip())[:40] or '(empty)'


def _note_undated(diag, pub):
    """Count one item whose date could not be read, remembering the shape it was written in."""
    if diag is None:
        return
    diag['undated'] = diag.get('undated', 0) + 1
    diag.setdefault('shapes', [])
    shape = date_shape(pub)
    if shape not in diag['shapes']:
        diag['shapes'].append(shape)


def feed_empty_reason(diag):
    """Why a feed that answered with items produced no rows, in the desk's own terms."""
    items = (diag or {}).get('items') or 0
    undated = (diag or {}).get('undated') or 0
    if undated and items and undated >= items:
        # every item carried a date and none of them could be read: the desk changed its format, not its day
        return ('answered with %d items and none had a readable date (pubDate shape %s)'
                % (items, (diag.get('shapes') or ['?'])[0]))
    if undated:
        return 'answered with %d items, %d of them undated (pubDate shape %s)' % (
            items, undated, (diag.get('shapes') or ['?'])[0])
    return 'the feed answered with no items'


def parse_publisher_list(xml, src=None, diag=None):
    """[(published_at ISO, text, url, has_video)] newest first, from the publisher's own sitemap.

    «الميرور بيأخّر الأخبار ساعات. المصدر الأساسي يبقى ليستة الناشر نفسه». Measured the
    same morning: aljazeera's own list carried a 07:40Z story while the Google mirror's newest row was 00:00Z - the
    list gives the publisher's publish time, the mirror gives a lagged one, and publish time is what decides whether
    a row is new on the screen. Same shape as parse_feed so nothing downstream needs to know which road it came by.

    A row with no readable date is counted, not dropped quietly. yallakora is the reason the date falls back to
    <lastmod>: its news:publication_date is a bare day (00:00 on every row), so the time of day only exists in
    lastmod - measured 2026-12-09, 200 rows, 200 of them carrying lastmod with a time.
    """
    import html as _html
    src = src or {}
    rows = []
    for block in re.findall(r'<url>(.*?)</url>', xml or '', re.S):
        loc = re.search(r'<loc>\s*([^<]+?)\s*</loc>', block)
        ti = re.search(r'<news:title>\s*(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?\s*</news:title>', block, re.S)
        pd = re.search(r'<news:publication_date>\s*([^<]+?)\s*</news:publication_date>', block)
        lm = re.search(r'<lastmod>\s*([^<]+?)\s*</lastmod>', block)
        if not (loc and ti):
            continue
        if diag is not None:
            diag['items'] = diag.get('items', 0) + 1
        title = _html.unescape(ti.group(1)).strip()
        url = _html.unescape(loc.group(1)).strip()
        when = None
        for raw in ((pd.group(1) if pd else ''), (lm.group(1) if lm else '')):
            raw = (raw or '').strip()
            if not raw:
                continue
            try:
                got = _parse_pubdate(raw)
            except (TypeError, ValueError):
                got = None
            if got is None:
                continue
            if got.hour == 0 and got.minute == 0 and got.second == 0 and len(raw) <= 10 and lm:
                continue
            when = got
            break
        if when is None:
            _note_undated(diag, (pd.group(1) if pd else '(no date)'))
            continue
        if src.get('list_local_offset_hours'):
            # Asked whether a list time taken from lastmod is the publish time. Measured
            # on yallakora 2026-12-09: story 577107's own page prints «02:25 ص 09/12/2026» (Cairo) and its sitemap
            # row says 2026-12-09T02:25:58+00:00 - the site writes its wall clock and labels it UTC, so the row read
            # two hours newer than the story was. The offset belongs to the desk and applies only to its list.
            when = when - dt.timedelta(hours=src['list_local_offset_hours'])
        if src.get('strip_prefix'):
            title = re.sub(src['strip_prefix'], '', title)
        if src.get('strip_suffix'):
            title = re.sub(r'\s+-\s+[^-]{1,40}$', '', title)
        rows.append((when.strftime('%Y-%m-%dT%H:%M:%SZ'), title.strip(), url, False))
    rows.sort(key=lambda r: r[0], reverse=True)
    return rows


# An RSS row carries a lead paragraph beside its headline, and this build read the headline and threw the
# paragraph away. Measured 2026-12-09 on the served file: 51 of 121 rows had no text at all, and 15 of them sat
# on desks whose own feed carried a real paragraph (aawsat 103-160 chars, youm7 187-212, almountakhab 26-40).
# It is a lead the outlet chose for the feed, not the article: it ships as `summary` and the row says so.
SUMMARY_MIN = 25
SUMMARY_MAX = 600
# A Google News mirror row is a link we can neither read nor resolve: measured 2026-12-09, 14 of 14 sampled
# mirror links answered with a Google page carrying no paragraph, so the publisher's story is one browser away
# and not one request away. Shipping the row would put a headline on the screen that nobody can open, so the
# row is not published at all - it is counted in the build report and left out of every file.
MIRROR_LINK = 'news.google.com/rss/articles'
# A channel that stops posting does not say so: a preview can be turned off, a username sold, an admin gone quiet.
# Measured 2026-12-09: 12 channels carried 54 of the build's items, so a channel going quiet is a hole in the
# coverage that nothing else reports. Six hours of silence is the mark, and it is a state, not a red gate.
CHANNEL_SILENT_HOURS = 6
# A channel quiet for two days is not quiet any more, it is paused - and the pause is the clock, not a list
# somebody maintains. It comes back on its own the first build that carries a new post, so nothing here has to be
# edited when a channel wakes up or dies: the threshold is the list.
CHANNEL_PAUSE_HOURS = 48


def is_mirror_link(url):
    """Whether this row points at a Google News mirror instead of the publisher's own page."""
    return bool(url) and MIRROR_LINK in url


def _html_unescape(text):
    import html as _h
    return _h.unescape(text or '')


def feed_summary(raw):
    """The lead paragraph an RSS row carries, cleaned, or '' when the row carries none.

    A Google News mirror puts a link in `<description>` and nothing else, so its text is the link plus the
    outlet's name - no paragraph, and '' is the honest answer for it rather than a sentence made of a URL.
    """
    if not raw:
        return ''
    if 'news.google.com' in raw:
        return ''
    txt = re.sub(r'<!\[CDATA\[(.*?)\]\]>', r'\1', raw, flags=re.S)
    txt = re.sub(r'<[^>]+>', ' ', txt)
    txt = _html_unescape(txt)
    txt = re.sub(r'\s+', ' ', txt).strip()
    # the outlet signs its own paragraph, and the signature is not part of the story
    txt = re.sub(r'\s*المصدر\s*:\s*\S.*$', '', txt).strip()
    txt = re.sub(r'\s*Source\s*:\s*\S.*$', '', txt, flags=re.I).strip()
    if len(txt) < SUMMARY_MIN:
        return ''
    return txt[:SUMMARY_MAX].rstrip()


def parse_feed(xml, src=None, diag=None):
    """[(published_at ISO, text, url, has_video, summary)] newest first, from an RSS 2.0 feed.

    The title is the whole row: a feed item's own words, with the outlet's own decorations removed - Youm7
    prefixes every headline with its name, and the Google News mirror appends the outlet after a dash.
    A Google News query answers with every outlet it has, so a feed that names its host keeps only the rows
    that outlet actually published; without that, "site:kooora.com" quietly returns other desks' headlines.
    A desk whose feed is a whole site's feed carries `sport_category`, and then an item is sport only when one of
    its own tags says so - see `_row` for the measurement.
    """
    import html as _html
    import xml.etree.ElementTree as ET
    src = src or {}
    text = xml or ''
    # Youm7 closes a CDATA inside <image> and leaves the tag open, which is not XML any parser will take
    text = re.sub(r'<image>.*?</image>', '', text, flags=re.S)
    rows = []

    def _row(title, link, pub, outlet, video=False, summary='', categories=()):
        if src.get('host') and outlet and src['host'].lower() not in outlet.lower():
            return
        # A desk can carry more than one sport tag: aawsat files football under both رياضة عالمية and رياضة سعودية,
        # and a single exact match would keep one and throw the other away. Measured on its own feed 2026-12-12:
        # 56 items tagged رياضة عالمية and 34 رياضة سعودية, against 29 المشرق العربي and 26 الاقتصاد in the same feed.
        _w = src.get('sport_category') or ()
        wants = (_w,) if isinstance(_w, str) else tuple(_w)
        wants = tuple(w.strip() for w in wants if str(w).strip())
        if wants and not any(w in (categories or ()) for w in wants):
            # A desk whose address is the whole site's feed is read on its own tag, not on its words. Measured
            # 2026-12-10 06:05Z on the feed aljazeera.net declares on its homepage: 25 items, 7 tagged رياضة and
            # the rest أخبار, سياسة, اقتصاد, صحة, علوم, تكنولوجيا. A row carrying no tag is not sport, because
            # nothing on it says it is; a row carrying the tag among others is.
            if diag is not None:
                diag['category_not_sport'] = diag.get('category_not_sport', 0) + 1
            return
        if diag is not None:
            diag['items'] = diag.get('items', 0) + 1
        if not title or not pub:
            # an item with no date at all is the same failure as one dated in a shape we cannot read, so it is
            # counted here rather than vanishing between the two branches
            if title:
                _note_undated(diag, pub or '(no pubDate)')
            return
        if src.get('strip_prefix'):
            title = re.sub(src['strip_prefix'], '', title)
        if src.get('strip_suffix'):
            # "عنوان - في الجول": the outlet is the feed's, not the headline's
            title = re.sub(r'\s+-\s+[^-]{1,40}$', '', title)
        try:
            when = _parse_pubdate(pub)
        except (TypeError, ValueError):
            when = None
        if when is None:
            # a date we cannot read is counted and its shape remembered, so the desk reports a format it does
            # not speak instead of an empty afternoon
            _note_undated(diag, pub)
            return
        rows.append((when.strftime('%Y-%m-%dT%H:%M:%SZ'), title.strip(), link, bool(video),
                     feed_summary(summary)))

    try:
        root = ET.fromstring(text)
        for it in root.iter():
            if not it.tag.endswith('item'):
                continue
            title = link = pub = outlet = None
            video = False
            summary = ''
            cats = []
            for ch in it:
                tag = ch.tag.split('}')[-1]
                if tag == 'title':
                    title = (ch.text or '').strip()
                elif tag == 'link':
                    link = (ch.text or '').strip() or ch.get('href')
                elif tag in ('enclosure', 'content', 'thumbnail', 'group'):
                    # A desk that attaches the clip to the item says so in its own
                    # markup - <enclosure type="video/mp4"> or media:content medium="video". That is the feed's
                    # equivalent of the Telegram embed, so it is read as a fact rather than guessed from the title.
                    if (ch.get('type') or '').startswith('video') or ch.get('medium') == 'video':
                        video = True
                elif tag in ('description', 'encoded'):
                    # `description`, or `content:encoded` where a desk puts the paragraph there instead
                    if not summary:
                        summary = ch.text or ''
                elif tag == 'pubDate':
                    pub = (ch.text or '').strip()
                elif tag == 'source':
                    outlet = ch.get('url') or (ch.text or '').strip()
                elif tag == 'category':
                    # an item may carry more than one tag, and one of them naming sport is enough
                    cats.append((ch.text or '').strip())
            _row(title, link, pub, outlet, video, summary, tuple(cats))
    except (ET.ParseError, ValueError):
        # a feed that will not parse still has items: read them as text rather than lose the desk
        for block in re.findall(r'<item[^>]*>(.*?)</item>', text, re.S):
            def _tag(name):
                m = re.search(r'<%s[^>]*>(.*?)</%s>' % (name, name), block, re.S)
                if not m:
                    return None
                v = m.group(1)
                v = re.sub(r'^<!\[CDATA\[(.*?)\]\]>$', r'\1', v.strip(), flags=re.S)
                return _html.unescape(v).strip()
            outlet = None
            m = re.search(r'<source[^>]*url="([^"]+)"', block)
            if m:
                outlet = m.group(1)
            video = bool(re.search(r'<enclosure[^>]+type="video/', block)
                         or re.search(r'<media:content[^>]+medium="video"', block)
                         or re.search(r'<media:content[^>]+type="video/', block))
            cats = tuple(_html.unescape(re.sub(r'^<!\[CDATA\[(.*?)\]\]>$', r'\1', c.strip(), flags=re.S))
                         for c in re.findall(r'<category[^>]*>(.*?)</category>', block, re.S))
            _row(_tag('title'), _tag('link'), _tag('pubDate'), outlet, video, _tag('description') or '', cats)
    rows.sort(key=lambda r: r[0], reverse=True)
    return rows[:src.get('cap', FEED_CAP)]


def throttled(err):
    """Whether a failed fetch was the desk rate-limiting us rather than the desk having nothing.

    Four Google News fetches back to back returned 403, and the same query answered
    eight seconds later. A fetcher that triggers its own throttle every cycle quietly stops seeing the sites,
    so the 403 is named as a throttle in the log instead of looking like a desk with no news.
    """
    return getattr(err, 'code', None) == 429


def blocked(err):
    """Whether a failed fetch was the desk refusing us outright (403), which a second try does not change.

    This used to be part of `throttled`, so an Akamai block named itself a rate limit
    and read as weather. It is its own word now, with its own streak and its own age.
    """
    return getattr(err, 'code', None) == 403


# A feed that fails with an HTTPError gets one more try before it is called down.
# This is a mitigation, not a fix. alaraby_sport answered 301 "redirect error that would lead to an infinite
# loop" from the runner's address at 19:13Z, and the same URL answered 200 to the same UA from elsewhere
# minutes later, so the decision lives in the CDN's read of the caller and not in the request this script
# sends; a UA change cannot be shown to fix it, and a browser UA is refused outright (403). What a retry can
# do is turn a one-shot decision into a recovered read. What it must do is say so, so a 301 reads as
# retried-and-recovered or as failed twice instead of as a quiet desk.
# Later: the retry is narrowed, not removed. A 301 is the address talking, not the
# desk, and when it points at itself the second request walks the same loop - so a redirect is read as "nothing
# new this cycle", named in `redirected` with its own counter, and the retry is kept for the errors that can
# actually answer on a second try.
FEED_HEADERS = {'User-Agent': RSS_UA,
                'Accept': 'application/rss+xml, application/xml;q=0.9, */*;q=0.8',
                'Accept-Language': 'ar,en;q=0.8',
                'Connection': 'close'}
FEED_RETRY_SECONDS = 2


def redirect_loop(err):
    """Whether this error is the opener refusing to follow a redirect that points at itself.

    A 301 is "the address moved", not "the desk is down", and when the address
    redirects to itself there is no page to read - a second request walks the same loop, so the retry costs a
    two-second sleep and returns nothing. The cycle treats it as nothing new and moves on.
    """
    return getattr(err, 'code', None) in (301, 302, 303, 307, 308) or 'infinite loop' in str(err)


def feed_failure(err):
    """The health row for a desk that failed this run, with a throttle named as a throttle."""
    if throttled(err):
        row = {'ok': False, 'throttled': True, 'status_code': 429,
               'error': 'throttled: %s' % (str(err)[:70] or 'rate limited')}
    elif blocked(err):
        row = {'ok': False, 'throttled': False, 'blocked': True, 'status_code': 403,
               'error': 'blocked: %s' % (str(err)[:70] or 'access refused')}
    else:
        row = {'ok': False, 'throttled': False, 'error': '%s: %s' % (type(err).__name__, str(err)[:80])}
    if getattr(err, 'retried', False):
        # it failed twice in one run: the row says so, or a redirect loop reads as a single bad minute
        row['retried'] = True
        row['error'] = 'failed twice: ' + row['error']
    return row


def fetch_feed(src, now=None, diag=None):
    """(text, retried): one GET per feed, one retry on an HTTPError, cache-buster where the outlet serves a stale copy.

    A redirect that points at itself is not retried - see redirect_loop(). The retry stays for server errors,
    which can answer on a second try; a loop cannot answer at all.

    `diag` carries back the answer's status code and the moment it was asked (`code`, `checked_at`). A desk whose
    own address answers while a second address on the same desk is read is two facts, and only the first one was
    being written down: measured 2026-12-09 22:20Z, kooora's row said the mirror served it while nothing said
    whether the publisher's list had answered at all, so "the list is empty" and "the list never loaded" read the
    same from the outside. The caller records both now, so the next reader does not have to guess which one it is.
    """
    url = src['url']
    asked_at = (now or now_utc()).strftime('%Y-%m-%dT%H:%M:%SZ')
    if src.get('cache_bust'):
        url += ('&' if '?' in url else '?') + '_=%d' % int((now or now_utc()).timestamp())
    try:
        resp = urllib.request.urlopen(urllib.request.Request(quote_url(url), headers=FEED_HEADERS), timeout=25)
        if diag is not None:
            diag['code'] = getattr(resp, 'status', None) or 200
            diag['checked_at'] = asked_at
        body = resp.read()
        return body.decode('utf-8', 'replace'), False
    except urllib.error.HTTPError as err:
        if diag is not None:
            diag['code'] = err.code
            diag['checked_at'] = asked_at
        # A redirect that points at itself is not worth a second request. Retrying it
        # walks the same loop, spends the sleep and the request, and the run learns nothing it did not know on
        # the first try. It goes back to the caller as "nothing new this cycle".
        if redirect_loop(err):
            raise
    time.sleep(FEED_RETRY_SECONDS)
    try:
        resp = urllib.request.urlopen(urllib.request.Request(quote_url(url), headers=FEED_HEADERS), timeout=25)
        if diag is not None:
            diag['code'] = getattr(resp, 'status', None) or 200
            diag['checked_at'] = asked_at
        body = resp.read()
        return body.decode('utf-8', 'replace'), True
    except urllib.error.HTTPError as err:
        if diag is not None:
            diag['code'] = err.code
            diag['checked_at'] = asked_at
        err.retried = True
        raise


def feed_content_is_stale(rows, now):
    """Whether a desk that answered has nothing publishable in the build window.

    A feed that answers 200 is not a feed that is alive. Measured on alarabiya_sport
    at 04:01Z: ok true, 30 rows, 22 kept in 24h, and its newest row 2026-12-08T21:58Z - six hours old, nothing
    inside the 360-minute display window. The request succeeded and the content had stopped, and only the second
    fact matters to the strip.

    2026-12-10: this read DISPLAY_MINUTES, and it does not only colour a verdict - it decides whether the run reads
    the desk's alternate address. A desk whose newest row was four hours old counted as stopped and its rows were
    replaced by an alternate's, while the strip still had hours of that desk to show. The screen window deciding
    which address is read is the same fault as the list gate that served a mirror over a working list: one number
    for what shows, used where the question is what to read. An alternate is worth a request when the desk has
    nothing publishable in the day, not when its newest row is older than the two hours the screen shows.
    """
    if not rows:
        return True
    return age_minutes(rows[0][0], now) > WINDOW_H * 60


# «الليستة تتفتح لما أحدث صف فيها أحدث من أحدث صف في الميرور بأكتر من ~٢٠ دقيقة».
LIST_AHEAD_MIN = 20
# A desk whose first address is a Google News query costs one request per build to the same host, and five desks
# on a two-minute cadence is ~120 requests an hour at Google - measured 2026-12-10 11:40Z over the 24 builds of
# the previous hour, one of which came back 429. The comparison the mirror exists for is a fact that moves in
# minutes, not seconds, so it is asked once every six builds (~14 minutes at the measured 2.3-minute cadence)
# instead of every build: the same signal for a sixth of the requests. Two desks are exempt - one whose mirror is
# the only road it has, and one whose list has never served - because for them the mirror is the answer, not the
# check.
MIRROR_EVERY_BUILDS = 6


def mirror_fetch_due(src, prev_health, now):
    """(due, cache): whether this build asks Google for this desk's mirror, and what the last answer was.

    The cache is what the skipped builds read: the newest row the mirror carried, and the newest row of it that
    could be published. A comparison against a number nobody can see is not a comparison, so `checked_at` travels
    with it and the served row says how old the check is instead of leaving the reader to read "no difference"
    into "not asked".
    """
    if 'news.google.com' not in (src.get('url') or ''):
        return True, {}
    cache = (((prev_health or {}).get('mirror_cache') or {}).get(src.get('name'))) or {}
    if not src.get('list_url'):
        # the mirror is this desk's only road: it is not a check, it is the source
        return True, cache
    if not cache:
        return True, {}
    if int(cache.get('builds_since') or 0) + 1 >= MIRROR_EVERY_BUILDS:
        return True, cache
    return False, cache


def read_x_wire(now, url=None, status_url=None, opener=None):
    """(pages, status): the profiles the worker read, and the counters of its last round.

    `pages` is {handle: html} and holds only the profiles whose page carried a post. `status` is
    {at, age_min, accounts_read, accounts_refused, refused, counters_at} and is returned even when the pages are not,
    because the counters are the one thing that can say `refused this round` instead of `no news`. A pages file older
    than X_WIRE_MAX_AGE_MINUTES is not returned as pages: the read did not happen this build, and its age is in the
    status so the row can carry the time it was last true instead of a zero.

    Nothing here decides whether a post ships. The page goes to `parse_x_profile`, which is the same function the
    direct read fed, so a wire page and an x.com page cannot be read two different ways.
    """
    pages, status = {}, {}
    # one opener for both reads, so a test can hand in a wire without a network and read the same code path
    _open = opener or urllib.request.urlopen
    try:
        req = urllib.request.Request(quote_url(url or X_WIRE_URL), headers={'User-Agent': UA})
        doc = json.loads(_open(req, timeout=25).read().decode('utf-8', 'replace'))
        at = doc.get('written_at')
        age = minutes_since(at, now)
        status = {'at': at, 'age_min': None if age is None else int(age),
                  'accounts_read': int(doc.get('accounts_read') or 0),
                  'accounts_refused': int(doc.get('accounts_refused') or 0), 'refused': {}}
        if age is not None and age <= X_WIRE_MAX_AGE_MINUTES:
            for handle, row in (doc.get('accounts') or {}).items():
                if isinstance(row, dict) and row.get('html'):
                    pages[handle] = row['html']
    except Exception as e:  # noqa: BLE001 - a wire that cannot be read is a state to report, not a crash
        status = {'at': None, 'age_min': None, 'accounts_read': 0, 'accounts_refused': 0, 'refused': {},
                  'error': '%s: %s' % (type(e).__name__, str(e)[:80])}
    # The counters file is written on every round, refusals included, and it is what names a refused round. The pages
    # file is written only when a round read something, so a refused round leaves the last good pages in place with
    # their own age on them rather than replacing them with an empty file that reads like "no news".
    try:
        req = urllib.request.Request(quote_url(status_url or X_WIRE_STATUS_URL), headers={'User-Agent': UA})
        st = json.loads(_open(req, timeout=25).read().decode('utf-8', 'replace'))
        # `or` here would read a refused round's 0 as "missing" and fall back to the pages file's last good 15,
        # which is the one number this file exists to keep honest: a zero that is in the file is the answer
        if st.get('accounts_read') is not None:
            status['accounts_read'] = int(st.get('accounts_read') or 0)
        if st.get('accounts_refused') is not None:
            status['accounts_refused'] = int(st.get('accounts_refused') or 0)
        status['refused'] = st.get('refused') or {}
        status['counters_at'] = st.get('written_at')
    except Exception:  # noqa: BLE001 - the pages file already carries the same counters when it was written
        pass
    return pages, status



def x_wire_counters(x_wire, x_from_wire, x_refused, now):
    """The two counters that ship, with a time on them, whichever side did the counting.

    A wire that was never written is not "no accounts refused": it is fifteen accounts the build runner refused, and
    a build that prints `x_accounts_refused 0` there is the zero the owner ruled out. So when the worker has no round
    to report, the build counts its own refusals and stamps the moment it saw them, and `counted_by` says which side
    the number came from. A worker round always wins when it exists, because it is the only side that can say how
    many of the fifteen it actually read.
    """
    if (x_wire or {}).get('counters_at'):
        return dict(x_wire, counted_by='worker')
    return dict(x_wire or {}, accounts_read=x_from_wire, accounts_refused=len(x_refused),
                counters_at=now.strftime('%Y-%m-%dT%H:%M:%SZ'), counted_by='build')

def x_fetch_due(prev_health, now):
    """(due, cache): whether this build asks X for its profiles, and what the last attempt answered.

    A profile that refuses the build runner refuses every profile in the same build, so the family is asked on a
    cadence of its own instead of fifteen requests every two minutes. Two conditions, and the second one is not a
    duplicate of the first: builds stop, and a block that lifts while the workflow is paused has to be found by the
    clock rather than by a build that never runs. A family that answered is due on the next build whatever the
    cache says - the cadence exists for the block, not for the source.
    """
    cache = ((prev_health or {}).get('x_cache') or {})
    if not cache or not cache.get('error'):
        return True, cache
    if int(cache.get('builds_since') or 0) + 1 >= X_EVERY_BUILDS:
        return True, cache
    try:
        checked = dt.datetime.strptime(cache.get('checked_at') or '', '%Y-%m-%dT%H:%M:%SZ')
    except (TypeError, ValueError):
        return True, cache
    if (now - checked.replace(tzinfo=dt.timezone.utc)).total_seconds() >= X_EVERY_HOURS * 3600:
        return True, cache
    return False, cache


def list_serves(list_rows, mirror_rows, now):
    """Whether the publisher's list carries this desk instead of its mirror.

    The window that decides which address to read is the build window, not the screen window. Measured 2026-12-10
    03:52Z: kooora's list answered 200 with 268 rows, newest 23:43:32Z - four hours old, nothing inside the
    120-minute screen window, 107 publishable inside the day - and the build served its mirror instead: thirty
    rows, every one a Google link, all dropped as `mirror_link`, zero on the screen. The list was the only road
    that could publish and the gate that closed it was the screen's two hours. The screen window decides what
    shows, and the ladder widens it; it has no business choosing which address is read.
    """
    usable = [r for r in (list_rows or ()) if age_minutes(r[0], now) <= WINDOW_H * 60]
    if not usable:
        return False
    return list_is_ahead(list_rows, mirror_rows)


def list_is_ahead(list_rows, mirror_rows):
    """Whether the publisher's list carries something newer than the mirror by more than LIST_AHEAD_MIN minutes.

    A relative test: the mirror's own age does not enter into it. An empty mirror is behind any list that has a row.

    `mirror_rows` is what the mirror can put on the screen, not every row it answered with. A Google News mirror
    answers with links to Google and nothing else, and every one of those rows is dropped further down as
    `mirror_link`; comparing the list against those rows kept a dead road because it was five minutes fresher than
    the list, and then dropped it and published nothing. Measured 2026-12-09 22:20Z, all nine mirror desks: kooora's
    mirror newest row 22:04Z against its list's 22:15Z, eleven minutes short of the gate and thirty rows of nothing
    on the screen; elwatannews' list 21:37Z against a mirror 21:56Z, so its gate could never open at all. The desk
    with rows that can be published keeps the relative test; a desk whose mirror cannot publish has nothing for the
    list to be behind, and the list wins on its own rows inside the window.
    """
    if not list_rows:
        return False
    if not mirror_rows:
        return True
    a = dt.datetime.strptime(list_rows[0][0], '%Y-%m-%dT%H:%M:%SZ')
    b = dt.datetime.strptime(mirror_rows[0][0], '%Y-%m-%dT%H:%M:%SZ')
    return (a - b).total_seconds() > LIST_AHEAD_MIN * 60


def _alternate_rows(rows, alt, src):
    """(rows): the alternate's rows with a tracker link replaced by the address it carries.

    A backup road is often an aggregator whose link is a redirect of its own: Bing News answers with
    `bing.com/news/apiclick.aspx?...&url=<the publisher's page>`. Publishing that link would put a redirect in the
    record where the story is, so the alternate declares the query parameter that carries the publisher's own
    address and the row is rebuilt with it. A row whose address is off the desk's host is dropped, the same rule
    `parse_feed` applies to an outlet name: a search for a desk answers with other desks' stories too.
    """
    param = (alt or {}).get('link_param') if isinstance(alt, dict) else None
    if not param:
        return rows
    out = []
    for r in rows:
        link = r[2] if len(r) > 2 else None
        target = (urllib.parse.parse_qs(urllib.parse.urlparse(link or '').query).get(param) or [None])[0]
        if not target:
            continue
        if src.get('host') and src['host'].lower() not in target.lower():
            continue
        out.append((r[0], r[1], target) + tuple(r[3:]))
    return out


def try_alternates(src, rows, now):
    """(rows, served_by, tries): read a desk's declared alternate when its own address has stopped moving.

    "the switch to the alternate is automatic, without anyone opening a file". A desk
    declares `alternates` (a list of addresses, or of dicts with `url` and an optional `cache_bust`) and the run
    moves to the first one that carries something newer than the address that went quiet. The primary's own
    rows are kept when no alternate beats them, so a declared-but-dead alternate costs one request and changes
    nothing. Every attempt is returned, so the health row can say what was tried and what it answered.
    """
    alts = src.get('alternates') or []
    if not alts or not feed_content_is_stale(rows, now):
        return rows, None, []
    primary_newest = rows[0][0] if rows else None
    tries = []
    for alt in alts:
        url = alt.get('url') if isinstance(alt, dict) else alt
        if not url:
            continue
        # an alternate declares its own flags as well as its address: a backup that answers a general search needs
        # `filter_sport`, and the row it produces has to be judged the way the desk's own rows are
        alt_src = dict(src, **{k: v for k, v in (alt.items() if isinstance(alt, dict) else [])
                               if k not in ('url', 'link_param')})
        alt_src['url'] = url
        alt_src['cache_bust'] = bool(alt.get('cache_bust')) if isinstance(alt, dict) else False
        try:
            text, _ = fetch_feed(alt_src, now)
            alt_rows = _alternate_rows(parse_feed(text, alt_src, {}), alt, src)
        except Exception as e:  # noqa: BLE001
            # an alternate that cannot be read is one line of evidence, never a failure of the desk
            tries.append({'url': url, 'error': '%s: %s' % (type(e).__name__, str(e)[:80])})
            continue
        tries.append({'url': url, 'rows': len(alt_rows),
                      'newest': alt_rows[0][0] if alt_rows else None})
        if alt_rows and (primary_newest is None or alt_rows[0][0] > primary_newest):
            return alt_rows, url, tries
    return rows, None, tries


def post_has_video(block):
    """Whether this post carries a video, read from markup the preview page already holds.

    The owner wants the video posts gone, not the channels, and he named the embed
    page as the real judge. Telegram marks a video in the post markup with tgme_widget_message_video and a
    <video> element, and the channel's own preview page carries that same markup, so the judgment costs no
    second request and needs no cache: a run that reads 26 channels already has the answer for every post.
    Checked against ?embed=1 on four posts (a goal clip and three text posts): the two agreed every time.
    A photo is not a video and is not caught here.
    """
    b = block or ''
    return 'tgme_widget_message_video' in b or '<video' in b


def post_has_photo(block):
    """Whether this post carries a picture, from the same markup the preview page already holds.

    2026-12-10: `body_kind` says what the source published, and `post` is the source's own word for a channel
    post, so it stays whatever the row contains. This answers the other question - what WE hold - and it is the
    only way `body_have: image` is a measurement instead of a guess. No second request: Telegram prints the
    picture as a tgme_widget_message_photo_wrap anchor with the file in its background-image, and the emoji are
    background images too, so they are skipped by their own host exactly as post_image_url skips them.
    """
    b = block or ''
    if 'tgme_widget_message_photo_wrap' in b:
        return True
    for u in re.findall(r"background-image:url\('([^']+)'\)", b):
        if 'telegram.org/img/emoji' not in u:
            return True
    return False


def parse_channel(html, diag=None):
    """[(published_at ISO, text, post, has_video, has_photo)] in page order (oldest first), from the public
    t.me/s preview.

    The post id comes from the preview's own data-post attribute, so every item can carry the url it came
    from without a second request.
    """
    out = []
    for block in re.split(r'tgme_widget_message_wrap', html or '')[1:]:
        m = re.search(r'<time[^>]*datetime="([^"]+)"', block)
        body = re.search(r'<div class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>', block, re.S)
        if not m or not body:
            continue
        try:
            at = dt.datetime.fromisoformat(m.group(1).replace('Z', '+00:00'))
        except ValueError:
            # This is where a post with a date we cannot read actually dies. The
            # post never reaches the loop that filters it, so a counter there can only ever read zero - measured
            # 2026-12-09 02:16Z, both loop counters 0 across 23 channels and 15 feeds. The count is kept per
            # channel so a markup change names the channel instead of thinning it out.
            if diag is not None:
                diag['undated'] = diag.get('undated', 0) + 1
            continue
        post = re.search(r'data-post="([^"]+)"', block)
        out.append((at.astimezone(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
                    clean(body.group(1)), post.group(1) if post else None, post_has_video(block),
                    post_has_photo(block), post_image_url(block)))
    return out


def _x_unescape(raw):
    """The words of one post out of a doubly-encoded JSON string.

    A profile page carries its posts as JSON inside a script, so a newline in the post arrives as a backslash-n
    that is itself escaped. Decoding twice is what turns it back into a newline; one pass leaves the literal
    two characters and the headline keeps a `\\n` in the middle of it.
    """
    s = raw or ''
    for _ in range(2):
        try:
            s = json.loads('"%s"' % s)
        except ValueError:
            break
    return s


def parse_x_profile(html, diag=None):
    """[(published_at ISO, text, status id, False)] from a profile page's own JSON, oldest first.

    Same row shape as `parse_channel`, so everything downstream - the sport test, the window, the short floor,
    the dedupe - runs on an X post and a Telegram post the same way. The time comes from `created_at_ms` in
    milliseconds, which is the post's own clock and not the page's; the words come from `full_text`.

    Measured 2026-12-10 11:16Z: `full_text` follows `created_at_ms` inside the same object on every one of the
    fifteen profiles read, which is what makes splitting on the timestamp and taking the first text after it a
    pairing rather than a guess. A chunk with no readable timestamp is counted as undated, the same way the
    preview parser counts one.
    """
    out = []
    for chunk in re.split(r'created_at_ms\\":', html or '')[1:]:
        ms = re.match(r'(\d{13})', chunk)
        body = re.search(r'full_text\\":\\"(.*?)\\"', chunk, re.S)
        if not ms or not body:
            if diag is not None:
                diag['undated'] = diag.get('undated', 0) + 1
            continue
        when = dt.datetime.fromtimestamp(int(ms.group(1)) / 1000, dt.timezone.utc)
        sid = re.search(r'status/(\d{15,25})', chunk)
        out.append((when.strftime('%Y-%m-%dT%H:%M:%SZ'), clean(_x_unescape(body.group(1))),
                    sid.group(1) if sid else None, False))
    out.sort(key=lambda r: r[0])
    return out


def get_x(url):
    """One GET on a profile page, with the agent a browser sends. See X_UA for why the header is the whole test."""
    req = urllib.request.Request(quote_url(url), headers={'User-Agent': X_UA,
                                                         'Accept-Language': 'ar,en;q=0.8'})
    return urllib.request.urlopen(req, timeout=25).read().decode('utf-8', 'replace')


def sources_summary(sources, not_carried, carried_x=0):
    """The one or two lines the sources page shows: how many sources are read, and one collapsed line for the rest.

    A count of what works, stated in Arabic numerals the way the rest of the file states a number, and the family we
    do not carry as a single line - never one row per unreachable address.

    `read` used to be `len(sources)`, which answered neither question: it counted a channel that failed as a source
    that worked, and it could never count an X account, because those rows are not on the page. It counts the rows
    that answered, plus the X accounts that answered (`carried_x`, from the same verdict `publish_sources` used).
    """
    # Owner 2026-12-19 (parent 20:29 EET): "news.json لسه فيه 3 حقول بأرقام عربية-هندية ... فيه مسار بيكتب news.json
    # بعد التحويل، أو مش بيعدّي على save_feed." The path was this line: it translated its own counts into Arabic-Indic
    # digits on purpose, so the conversion at the write was not the only rule about this file - and a count is a
    # number on the screen, read as a number. The counts are Latin digits here, at the source.
    read = sum(1 for s in sources if s['ok']) + carried_x
    line = '%s مصدر شغال' % read
    missing = []
    for kind, nc in sorted(not_carried.items()):
        n = int(nc.get('count') or 0)
        if not n:
            continue
        missing.append({'kind': kind, 'count': n, 'why': nc.get('why'),
                        'names': sorted(str(nm)[2:] if str(nm).startswith('x:') else str(nm)
                                        for nm in (nc.get('names') or []))})
    collapsed = None
    if missing:
        collapsed = 'و%s حساب %s مش متقرا' % (sum(m['count'] for m in missing),
                                             ' على '.join(sorted(m['kind'].upper() for m in missing)))
    return {'read': read, 'line_ar': line, 'not_carried_line_ar': collapsed,
            'not_carried': missing}


def publish_sources(per):
    """(the rows the page publishes, the families it does not carry, how many of those it did) from the health map.

    Two defects lived in one comprehension here (2026-12-10): it built `https://t.me/s/<name>` for every row, and it
    labelled every row `telegram`, so the fifteen X profiles in `per` (names prefixed `x:`) went out as telegram
    channels at an address that was never the source. The address now comes from the kind, and the X family is
    counted instead of published: x.com refuses this runner and the public syndication endpoint answers 429 with no
    post, so there is no route that is not a login or a bypass, and a list of addresses we cannot reach is the same
    defect as fifteen dead channel rows.

    2026-12-11: the counting had its own defect, and it was the same one. Every X row was counted as not carried
    whatever it answered, so on the build that served 06:25:30Z the file said «و١٥ حساب X مش متقرا» while that
    run's own status file said `sources_not_carried: 1` - fourteen of the fifteen had been read. The verdict is now
    `not_carried_channel()`, the one the run report asks, and the accounts that answered are returned as `carried`
    so the page's number can include them.
    """
    rows = []
    for n, v in sorted(per.items()):
        kind = v.get('kind') or ('x' if str(n).startswith('x:') else 'telegram')
        row = {'name': n, 'name_ar': v.get('name_ar') or n, 'url': source_url(n, kind), 'kind': kind,
               # the row's verdict is the same one the counter states: a page that carried no post is not ok
               'ok': bool(v.get('ok')) and v.get('posts') != 0,
               'posts': v.get('posts'), 'items': v.get('items_kept'), 'newest': v.get('newest'),
               'error': v.get('error')}
        # a blocked source says so, with the attempts and the dates it was measured: a row that only says "not ok"
        # cannot be told from a channel that went quiet
        for k in ('state', 'reason', 'blocked', 'attempts', 'first_seen', 'last_seen', 'checked_at'):
            if v.get(k) is not None:
                row[k] = v[k]
        rows.append(row)
    sources = [r for r in rows if r['kind'] != 'x']
    # the address of an X profile stays off the row list - a row is an address the page claims was read - but an
    # account that answered this build was read, so it is counted in the number the page states.
    not_carried = {}
    carried = 0
    for r in rows:
        if r['kind'] != 'x':
            continue
        v = per.get(r['name']) or {}
        if not not_carried_channel(r['name'], v):
            carried += 1 if r['ok'] else 0
            continue
        nc = not_carried.setdefault('x', {'count': 0, 'names': [], 'why': X_NOT_CARRIED_WHY,
                                          'state': r.get('state'), 'attempts': r.get('attempts'),
                                          'first_seen': r.get('first_seen'), 'last_seen': r.get('last_seen')})
        nc['count'] += 1
        nc['names'].append(r['name'])
    return sources, not_carried, carried


def source_url(name, kind=None):
    """The address a source row was actually read at.

    An X profile is not a telegram channel. The sources block built `https://t.me/s/<name>` for every row in `per`,
    and `per` holds the X profiles under names prefixed `x:` - so fifteen rows published an address that was never
    the source, and every one of them read 403 to anyone who checked it (2026-12-10). The kind decides the address.
    """
    if (kind or ('x' if str(name).startswith('x:') else 'telegram')) == 'x':
        return 'https://x.com/%s' % str(name)[2:]
    return 'https://t.me/s/%s' % name


def post_url(source, post):
    """The address of one post, from the source it came from.

    A status id is not a Telegram path: feeding one to `t.me/<id>` would put a broken link on the strip, and
    the link is the only way back to the story.
    """
    if not post:
        return None
    if str(source).startswith('x:'):
        return 'https://x.com/%s/status/%s' % (str(source)[2:], post)
    return 'https://t.me/%s' % post


def age_minutes(published_at, now):
    """Whole minutes between a stored published_at and now; a bad stamp is infinitely old, never fresh."""
    try:
        when = dt.datetime.strptime(published_at, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=dt.timezone.utc)
    except (TypeError, ValueError):
        return 10 ** 9
    return int((now - when).total_seconds() // 60)


def item_id(title):
    return hashlib.sha1(norm(title).encode('utf-8')).hexdigest()[:12]


def _count_reason(stats, name, reason):
    """Count a dropped item globally and per source.

    The file already said how much the filter took and never said from where, so "which desk lost the 46
    listings" could not be answered from the served file and every diagnosis needed a fresh measurement.
    """
    if stats is None:
        return
    stats.setdefault('reasons', {})
    stats['reasons'][reason] = stats['reasons'].get(reason, 0) + 1
    src = name or '?'
    by_src = stats.setdefault('reasons_by_source', {}).setdefault(src, {})
    by_src[reason] = by_src.get(reason, 0) + 1


def _count_short(stats, name):
    """Count a post dropped for carrying fewer than MIN_ARABIC_LETTERS Arabic letters.

    The drop already lands in `short_title` beside the older twelve-character rule, and that number mixes two
    different faults. This is the floor the strip needs, said under its own name, globally and per source, so
    "how much of the feed is emoji" is a number a reader can see every build.
    """
    if stats is None:
        return
    stats['filtered_short'] = stats.get('filtered_short', 0) + 1
    src = name or '?'
    by_src = stats.setdefault('filtered_short_by_source', {})
    by_src[src] = by_src.get(src, 0) + 1


def display_count(log_items, name, now):
    """How many of a desk's kept items sit inside the window the screen actually shows.

    items_kept counts the build window (WINDOW_H = 24h) and the strip shows DISPLAY_MINUTES (6h), so the two
    numbers answer different questions. Measured on 2026-12-08: kooora read items 28 with zero lines on the
    strip, and the row looked healthy.
    """
    return sum(1 for l in log_items
               if l['channel'] == name and age_minutes(l['published_at'], now) <= display_minutes())


def screen_counts(items, now, window=None):
    """Per desk: what it actually has on the strip, counted from the file that ships.

    The strip is `items`, not `log_items`. A line carried from an earlier build is on the screen, so it counts,
    and a build that read nothing new while a carried line is displayed must not report zero. Measured
    2026-12-09 14:16Z: aljazeera_sport's row read items_display 0 while a line of it published 10:48:01Z was
    in the file, because the count read the build's log and that line came from an earlier build.
    """
    out = {}
    for it in items or ():
        name = it.get('source')
        at = it.get('published_at')
        if not name or not at or age_minutes(at, now) > (window or display_minutes()):
            continue
        row = out.setdefault(name, {'count': 0, 'newest': None, 'oldest': None})
        row['count'] += 1
        if row['newest'] is None or at > row['newest']:
            row['newest'] = at
        if row['oldest'] is None or at < row['oldest']:
            row['oldest'] = at
    return out


OFF_STATE_AR = {'source_refuses_access': 'المصدر رافض الوصول'}
# Every state a served row can carry gets a sentence, because a state with no label is the state where the
# screen goes empty and the user cannot tell why. They are separate sentences because they ask the user to
# do different things: a desk that stopped publishing still has old content that may be true, a desk that
# did not answer tells us nothing at all, and a desk that answered with nothing new is not broken. A row
# says redirect only when urllib could not follow the address - it follows 301/302/303/307/308 by itself,
# so what is left is a loop pointing at itself - and the sentence is what the screen has to show then.
# A desk can keep lines on the screen after its feed turns into a Google mirror feed: those lines were read off
# the desk before the switch and they leave the strip on their own as they age out. The state word stays the same
# - the feed publishes nothing - and this sentence says which of the two a reader is looking at, so the row never
# says "excluded from publishing" beside nine lines it is publishing.
MIRROR_ONLY_WITH_CARRIED_AR = 'الفيد بقى مرايا جوجل — اللي على الشاشة سطور قديمة بتخرج لوحدها'
STATE_AR = {'stale': 'الديسك ده وقف',
            'quiet_on_display': 'المصدر بينشر، ومفيش منّه سطر جوّه نافذة العرض',
            'cadence_unknown': 'مفيش تاريخ كفاية نحكم بيه على إيقاع المصدر',
            'not_publishable': NOT_PUBLISHABLE_AR,
            'channel_silent': 'القناة ساكتة من ٦ ساعات أو أكتر',
            'paused': 'القناة ساكتة ٤٨ ساعة — متوقفة لحد أول بوست جديد',
            'preview_off': 'القناة قافلة المعاينة',
            'failed': 'المصدر مش راد',
            'empty': 'المصدر رد ومفيش عنده جديد',
            'redirect': 'المصدر اتغيّر عنوانه'}


def feed_state(h):
    """One word per desk: ok, stale or failed, and it is about the source, not about the strip.

    `state` answers "is this desk publishing", so it reads the age of the newest line on the wire. It never
    reads `items_display`, which answers a different question - how much of the desk is on the screen. A desk
    whose wire stopped at 07:40Z read ok while a mirror-lagged line of it was still on the strip, and the word
    described the strip instead of the desk.
    """
    if not h:
        return 'failed'
    if not h.get('ok'):
        return 'failed'
    if h.get('redirect'):
        return 'redirect'
    age = h.get('wire_age_minutes')
    if age is None:
        # no wire timestamp at all: the desk answered with no rows, or the row predates the measurement. What
        # it kept is the only thing left to answer with, and zero lines on the screen is a stopped desk
        return 'ok' if h.get('items_display') else 'stale'
    return 'stale' if age > display_minutes() else 'ok'


def feed_source_row(src, h, stats=None, known_row=None):
    """One served row per feed, with the two invariants the row kept breaking.

    A desk with nothing on the screen has no `newest` - the old field was read before any filter, so three desks
    served items 0 beside a newest 15 minutes old. And a desk that is switched off says off, instead of reading ok
    beside items 0 as if it had contributed something. `newest_on_wire` keeps the unfiltered timestamp for the
    reader who needs to tell a quiet desk from a broken one.
    """
    h = h or {}
    row = {'name': src['name'], 'name_ar': src.get('name_ar'), 'url': src['url'],
           'lang': src.get('lang'), 'publish': bool(src.get('publish', True)),
           'ok': bool(h.get('ok')),
           'state': (REFUSED_KNOWN_STATE if src.get('off_reason') == 'source_refuses_access'
                     else 'off') if not src.get('publish', True) else feed_state(h),
           'items': h.get('items_kept'), 'items_display': h.get('items_display'),
           'videos_dropped': h.get('videos_dropped'), 'clips_dropped': h.get('clips_dropped'),
           'dropped_by_reason': (stats or {}).get('reasons_by_source', {}).get(src['name'], {}),
           'newest': h.get('newest_display') if h.get('items_display') else None,
           'newest_on_wire': h.get('newest'),
           # both ends of what this desk has on the screen, and the age of the older one: a row that says how
           # many lines it shows and not how old the oldest is leaves the reader to guess the strip's real age
           'oldest_displayed': h.get('oldest_displayed') if h.get('items_display') else None,
           'oldest_displayed_age_minutes': (h.get('oldest_displayed_age_minutes')
                                            if h.get('items_display') else None),
           # one word for a reader scanning sixteen rows: the strip shows a line newer than anything this build
           # read off the wire, so a mirror dropped rows. It is the same fact as the two timestamps above it,
           # put where a human can see it without subtracting dates in his head.
           'screen_ahead_of_wire': bool(h.get('newest_display') and h.get('newest')
                                        and h.get('newest_display') > h.get('newest')),
           'error': h.get('error')}
    # Which address on the desk actually carried the rows, and what the publisher's list answered. A desk with two
    # addresses needs both facts on the row: `mirror_only` alone said the mirror was all there was, and could not
    # tell a list that answered with nothing from a list that was never opened. Measured 2026-12-09 22:20Z: kooora
    # and elwatannews both read as mirror-only with a list configured and answering 200.
    if h.get('served_by'):
        row['served_by'] = h['served_by']
    if h.get('list_rows_in_window') is not None:
        row['list_rows_in_window'] = h['list_rows_in_window']
    if h.get('list_fetch'):
        row['list_fetch'] = h['list_fetch']
    # "the source that was not verified shows, with its reason written next to
    # it". `state` stays a machine word; `state_ar` is what the screen prints, so the row reads «المصدر رافض
    # الوصول» and never a bare Latin token.
    # The row says exactly what the block says about this desk - refused_known,
    # stale or empty - and since when, so the sources screen cannot tell a different story from source_health.
    if known_row:
        # the row says exactly what the block says, and the block splits stale from empty on the wire: a desk
        # that stopped and a desk that published nothing the filters kept are two different words for the user
        row['state'] = known_row.get('state')
        row['since'] = known_row.get('since')
        if known_row.get('stale_after_hours'):
            row['stale_after_hours'] = known_row['stale_after_hours']
        # the size of the exclusion travels with the verdict, so a reader counting what a desk lost does not have
        # to open source_health to find the number the word was built from
        if known_row.get('mirror_rows') is not None:
            row['mirror_rows'] = known_row['mirror_rows']
    label = OFF_STATE_AR.get(src.get('off_reason') or '')
    if label:
        row['state_ar'] = label
        row['refused_since'] = src.get('decided')
    # after every way `state` can be set, including the known row's, so the sentence always matches the word
    if 'state_ar' not in row and row.get('state') in STATE_AR:
        row['state_ar'] = STATE_AR[row['state']]
    if row.get('state') == 'not_publishable' and row.get('items_display'):
        row['state_ar'] = MIRROR_ONLY_WITH_CARRIED_AR
    # `ok` on a feed row means "answered and published", and the two were the same thing until a desk whose rows
    # were all Google mirrors kept `ok: true` while nothing of it could be published. Measured 2026-12-10 11:33Z:
    # alarabiya_sport read 30 rows, published 0, and its row said ok. A desk that read rows and put nothing on
    # the strip is degraded whatever its state word calls it, and it says why on the same row.
    if h and h.get('ok') and not h.get('items_kept'):
        row['ok'] = False
        row['degraded'] = True
    if row.get('state') == 'not_publishable':
        row['ok'] = False
        row['degraded'] = True
        row['reason'] = NOT_PUBLISHABLE_REASON.get(src['name']) or NOT_PUBLISHABLE_AR
    # set only when the desk needed the retry, so a normal row keeps its shape
    if h.get('retried'):
        row['retried'] = True
    return row



def feed_sources_rows(health_block, feed_health, stats=None):
    """One served row per feed, carrying the same verdict source_health carries for that desk.

    The mirror_only verdict was computed in source_health and read only there, so a desk whose every row was a
    Google News mirror served `ok` in feed_sources. The two lists then said different things about the same desk:
    nine desks read as publishing normally on the sources screen while nothing of theirs could be published at
    all. One map feeds both lists now, so a state that exists in one cannot be missing from the other.
    """
    known_by_name = {r['name']: r for r in ((health_block.get('known') or [])
                                            + (health_block.get('refused_known') or [])
                                            + (health_block.get('mirror_only') or []))}
    return [feed_source_row(src, (feed_health or {}).get(src['name']), stats, known_by_name.get(src['name']))
            for src in FEEDS]


# 2026-12-11 (parent): «عدّاد لكل نادي متابَع». The strip is measured by its headlines - that is what the screen
# draws - and the body count travels beside it so the difference between "on the strip" and "mentioned in a story"
# is a number and not an argument. Measured at 17:30Z on 145 items: Ahly 27 headlines / 32 more in a body,
# Real Madrid 11, Manchester United 0.
CLUBS_FOLLOWED = (
    ('ahly', re.compile(r'الأهلي|الأهلى|الاهلي')),
    ('real_madrid', re.compile(r'ريال مدريد|الريال|الملكي')),
    # «مانشستر» alone is City too: measured on the same file, both rows the loose pattern caught were مانشستر سيتي,
    # so the club name needs its own word.
    ('man_utd', re.compile(r'مانشستر يونايتد|مان يونايتد|اليونايتد')),
)


def club_news_counts(items):
    """{club: {headline, body_only, total}} for the clubs the owner follows, over the strip that ships."""
    out = {}
    for key, rx in CLUBS_FOLLOWED:
        head = body_only = 0
        for it in items or []:
            title = it.get('title_ar') or ''
            if rx.search(title):
                head += 1
            elif rx.search(it.get('body_ar') or ''):
                body_only += 1
        out[key] = {'headline': head, 'body_only': body_only, 'total': head + body_only}
    return out


def apply_source_share(ordered, limit, share=SOURCE_SHARE, stats=None):
    """(items): the newest lines, with no single desk owning more than its share of the strip.

    `ordered` is every eligible line in rank order, not the capped list: a line that stands aside has to make room
    for another desk's line, and reading only the capped list would leave a hole instead of a replacement. The share
    is a floor on the ceiling, not a block: when the other desks cannot fill the strip, the ceiling rises for every
    desk together - one line each per step, so the extra is spread evenly - until the strip is full or every desk
    has given all it has. A quiet hour therefore shows everything it has rather than a strip with holes in it.
    """
    # 2026-12-11 (parent): «كل قناة تحت ١٠٪» means under it, so the ceiling is a floor of the share and not a
    # round: 145 lines at 10% is 14, and 14 is 9.7% of the strip. The raise below is what lets a thin night fill
    # instead of showing holes, and it is the reason a desk could reach 16 of 145 (11%) with the share set at 10 -
    # so it is allowed only when the pool is too thin to fill the strip from distinct desks, and it is not allowed
    # to spend the spread on one desk while sixteen others are on screen.
    ceiling = max(1, int(limit * share))
    raise_allowed = len({it.get('source') for it in ordered}) < 8
    while True:
        per, aside = {}, set()
        for it in ordered:
            src = it.get('source')
            if per.get(src, 0) < ceiling:
                per[src] = per.get(src, 0) + 1
            else:
                aside.add(it.get('id'))
        kept = [it for it in ordered if it.get('id') not in aside]
        if len(kept) >= limit or not aside or ceiling >= limit or not raise_allowed:
            break
        ceiling += 1
    items = kept[:limit]
    if stats is not None:
        # a file that states how many lines the cap and the share took, so the size of both is a number in the file
        # instead of an arithmetic a reader has to redo from a total that does not add up
        stats['cap_cut'] = {'before': len(ordered), 'after': len(items), 'dropped': len(ordered) - len(items)}
        stats['source_share'] = {'ceiling': ceiling, 'deferred': len(aside), 'limit': limit,
                                 'sources_on_screen': len({it.get('source') for it in items})}
    return items

def drop_unread_picture_rows(items, body_candidates=None, stats=None):
    """Drop a line whose only content is a picture nobody read, and count it.

    2026-12-11 (parent): a row whose only content is a picture is a caption, not the news, and the owner asked for
    the story behind a picture rather than the picture's label on the strip. Measured on the served file at 00:56Z:
    3 rows carried `body_have: image` and no `body_ar` at all, so the reader saw a line it could not open. The row
    leaves the file before the body budget and the per-desk counts spend anything on it, and the number is written
    so the loss is visible instead of the rows going quiet. Reading the picture into a real lineup is its own piece
    of work; this is the half that needs no new reader.

    The fact is the item's own - a picture, no text, no lineup read off that picture - because `body_have` is a
    label the report path writes later, and the build has already filled `has_image` and `lineup_ar` by here.
    """
    items = list(items or [])
    unread = [it for it in items
              if it.get('has_image') is True and not (it.get('body_ar') or '').strip()
              and not it.get('lineup_ar')]
    if unread:
        gone = {id(it) for it in unread}
        items = [it for it in items if id(it) not in gone]
        if body_candidates is not None:
            body_candidates = [pair for pair in body_candidates if id(pair[0]) not in gone]
    if stats is not None:
        stats.setdefault('body', {})['unread_pictures'] = len(unread)
    return items, body_candidates


def build(posts_by_channel, now, feeds=None, prev_items=None, failed_sources=(), clips=None,
          videos=None, stats=None, graphic=None, names_ar=None, articles=None, prev_window_minutes=None,
          body_candidates=None):
    """Pure: (items, log_items). posts_by_channel: {channel: [(published_at, text)]}.

    feeds: [{'name', 'publish', 'rows': [(published_at, text, url)]}] - the second layer, already fetched.
    prev_items: the items of the file already published, so a headline inside the window stays on screen even
    after it ages out of a channel's preview page.
    failed_sources: source names that failed this run; they are named in source_health, and their headlines are
    carried with everyone else's rather than being the only ones kept.
    clips: an optional dict the caller owns; clip_reason() drops are counted into it per source, so the run
    report can say how many lines the title filter removed and from where.
    stats: an optional dict for the run's own numbers - how many lines each reason took, and how many the
    story dedupe merged.
    videos: the same for posts that carry a video. Kept apart from clips because the two are different
    judgments - one reads the post's own markup, the other reads its words - and the run has to be able to
    say which one took what.
    articles: the same again for the body fetch: how many pages were asked for and how many gave a story, so a
    desk whose link goes to Google is a counted number rather than a silence.
    """
    cutoff = now - dt.timedelta(hours=WINDOW_H)
    seen, items, log_items = set(), [], []
    # pictures that could be a lineup, ranked and read after the loop: the budget belongs to the best candidate,
    # not to whichever channel came first
    graphic_candidates = []
    # ids the raw-line rule killed this run: the carry has only the cleaned title, so without this the same
    # item comes straight back through the carry in the same run
    raw_dropped = set()
    for name, posts in posts_by_channel.items():
        for row in posts:
            at, text = row[0], row[1]
            post = row[2] if len(row) > 2 else None
            video = bool(row[3]) if len(row) > 3 else False
            # a row cached by an older build has four fields and no verdict on the picture: it is left out
            # rather than called a photo or called nothing
            photo = bool(row[4]) if len(row) > 4 else None
            # 2026-12-12 (owner): the picture's own address, from the same block the flag is read off. The
            # served file had the flag on 43 rows and the address on none, so the app had nothing to load and
            # the flag was the only thing that knew a picture existed.
            image = row[5] if len(row) > 5 else None
            try:
                when = dt.datetime.strptime(at, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=dt.timezone.utc)
            except ValueError:
                # A row whose date cannot be read is a row thrown away in silence, and
                # that is the defect family this lane spent the night clearing. It is counted like every other
                # drop, so a desk that changes its date format shows up as a number instead of as a quiet hour.
                _count_reason(stats, name, 'unparseable_date')
                continue
            # The feed loop counted what it dropped and this one did not, so 192
            # posts a build left the file in silence - measured 2026-12-09 01:57Z against 382 read: 89 older
            # than the window, 79 not sport, 9 near-duplicates, 7 cut lines, 4 short or already seen, 4 not
            # news. Same defect as the feed loop, bigger, so it gets the same counters and the same reason keys.
            if when < cutoff or when > now + dt.timedelta(hours=1):
                _count_reason(stats, name, 'outside_window')
                continue
            if is_not_news(text):
                _count_reason(stats, name, 'not_news')
                continue
            # A post that carries a video is not a headline, whatever its words
            # say. This is the owner's own test and it runs before the title patterns, because the markup is
            # the fact and the words are only the second line.
            if video:
                if videos is not None:
                    videos[name] = videos.get(name, 0) + 1
                # the counter alone left twenty posts a build leaving one channel with no line anywhere saying
                # why: a drop is a drop, and it says its reason in the same place every other drop does
                _count_reason(stats, name, 'video')
                continue
            if not is_sport(text):
                _count_reason(stats, name, 'not_sport')
                continue
            # the preview cuts a long post after its first lines: that is fine for a headline, but a post
            # whose FIRST line is itself cut has no headline to show
            first_line = next((l for l in text.split('\n') if l.strip()), '')
            if first_line.rstrip().endswith('\u2026'):
                _count_reason(stats, name, 'cut_line')
                continue
            # minute-by-minute goal alerts are not headlines: "د90+6' | هدف سادس..." and the cheer posts
            if re.match(r'^د\s*\d', text.strip()) or re.search(r'([\u0600-\u06ff])\1{5,}', text):
                _count_reason(stats, name, 'goal_alert')
                continue
            title = headline(text)
            raw_reason = _raw_pointer_reason(text)
            reason = clip_reason(title) or raw_reason
            if reason:
                # the carry has only the cleaned title, so an item the raw-line rule kills has to be remembered
                # here or it comes straight back through the carry in the same run
                if raw_reason:
                    raw_dropped.add(item_id(title))
                # Counted, never silent. A filter that removes a fifth of the file
                # without saying so looks exactly like a quiet afternoon on the screen below.
                if clips is not None:
                    clips[name] = clips.get(name, 0) + 1
                _count_reason(stats, name, reason)
                continue
            key = norm(title)
            # The floor before the shape rules: a post of emoji has a key of length zero and would already die
            # at twelve characters, but "👀🔥" beside a two-word line does not, and neither does a bare score.
            if arabic_letters(title) < MIN_ARABIC_LETTERS:
                _count_reason(stats, name, 'short_title')
                _count_short(stats, name)
                continue
            if len(key) < 12 or key in seen:
                _count_reason(stats, name, 'short_title' if len(key) < 12 else 'seen_title')
                continue
            # the same story posted twice with a different tail is one item
            if any(key[:45] in k2 or k2[:45] in key for k2 in seen):
                _count_reason(stats, name, 'dup_key')
                continue
            seen.add(key)
            iid = item_id(title)
            item = {'id': iid, 'title_ar': title, 'published_at': at,
                    'source': name, 'url': post_url(name, post)}
            if image:
                item['image_url'] = image
                item['image_url_source'] = 'telegram post page'
            if photo is not None:
                # 2026-12-10: measured, not assumed - `label_body_kind` turns it into `body_have`, so a row with
                # no words says whether its substance is a picture or nothing at all.
                # 2026-12-12: `has_image` is re-read off `image_url` for every row before the write, carried rows
                # included, so it can no longer be a flag that exists on one branch and nowhere else.
                item['has_image'] = bool(image) if image is not None else photo
            # The line is capped for the bar, the story is not. A body no longer than
            # the line it came from is not a body, so it rides only when it adds something to read.
            body = body_text(text, name)
            if len(body) > len(title) + 20:
                # 2026-12-10: the body is the rest of the post, not the whole of it. It carried the headline too,
                # so a post with more than a headline wrote its first sentence on the screen twice - once as the
                # title and again at the head of the body box. Measured on the served file at 13:43Z: 12 rows, all
                # of them posts, body starts with its own title.
                rest = body_after_title(title, body)
                if rest:
                    item['body_ar'] = rest
            # The caption points at a picture and the picture holds the news. Only
            # for a caption too short to be the story, only when the tool is on the machine. The attempt itself
            # is made after the loop, best candidate first - a budget spent in channel order read five posters
            # and left the real lineup unread (measured 2026-12-08: attempted 6, too_few 5, weak 1, numbers 0).
            # «الكابشن جيت مش ترتيب» - the lineup word, or six names, or the
            # picture is not opened at all. Eleven posters were OCRd in one build for a result of too_few.
            if (post and not str(name).startswith('x:') and graphic is not None
                    and len(title) < GRAPHIC_TITLE_MAX and lineup_caption(text)):
                # A status id is not a Telegram path: there is no embed page at t.me/<id>, so an X post is not
                # a picture candidate. The picture reader opens a page and this would be a 404 dressed up as an
                # attempt, which is the one thing the graphic counters must not do.
                graphic_candidates.append({'item': item, 'post': post, 'title': title, 'text': text})
            items.append(item)
            log_items.append({'id': iid, 'channel': name, 'published_at': at})
    # The pictures are read after the carry, not here. A post that arrived on an
    # earlier build never re-entered this loop, so it was never queued again: the Marca lineup was attempted
    # once, the post aged out of the channel's twenty-post preview, and the queue below the loop never saw it.
    # the second layer: a feed's title is already a headline, so it skips the Telegram-only filters (a Youm7
    # headline such as "الأهلى يفتقد جهود توفيق محمد" names no sport word and would be dropped by is_sport)
    for src in (feeds or []):
        if not src.get('publish'):
            continue
        name = src['name']
        for row in src.get('rows') or []:
            at, text = row[0], row[1]
            url = row[2] if len(row) > 2 else None
            video = bool(row[3]) if len(row) > 3 else False
            summary = row[4] if len(row) > 4 else None
            if is_mirror_link(url):
                # counted, never shipped: the loss is real and it belongs in the report, not on the screen
                _count_reason(stats, name, 'mirror_link')
                continue
            try:
                when = dt.datetime.strptime(at, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=dt.timezone.utc)
            except ValueError:
                # A row whose date cannot be read is a row thrown away in silence, and
                # that is the defect family this lane spent the night clearing. It is counted like every other
                # drop, so a desk that changes its date format shows up as a number instead of as a quiet hour.
                _count_reason(stats, name, 'unparseable_date')
                continue
            # Four paths dropped a feed row and recorded nothing, so the only number
            # the file carried was the survivor count - and a row whose loss came from a filter still read as
            # "none inside the 360-minute display window". Each of the four now says what it took, in the same
            # counters the clips already use, so `dropped_by_reason` adds up to the rows the desk sent.
            if when < cutoff or when > now + dt.timedelta(hours=1):
                _count_reason(stats, name, 'outside_window')
                continue
            if is_not_news(text):
                _count_reason(stats, name, 'not_news')
                continue
            # a feed item with a video enclosure is the same fact as a Telegram post with a video: the row's
            # own markup says it is a clip, so it does not enter on the strength of its title
            if video:
                if videos is not None:
                    videos[name] = videos.get(name, 0) + 1
                # the counter alone left twenty posts a build leaving one channel with no line anywhere saying
                # why: a drop is a drop, and it says its reason in the same place every other drop does
                _count_reason(stats, name, 'video')
                continue
            # A desk whose address is a sport section does not have to prove it
            # again, and the strict test was rejecting real football from one. Measured 2026-12-09 01:57Z on
            # aljazeera_sport (site:aljazeera.net/sport): 12 rows inside the window, 6 of them dropped as "not
            # sport", and all six were football (Salah, Atletico and Barcelona, Inter, Tottenham, an academy in
            # Damascus, a Felix interview). The flag is per source and only on an address that cannot return
            # anything else. A Google News mirror of a whole site does not qualify: elwatannews is one and 18 of
            # its 19 drops that hour were politics, economy and accidents. aawsat_sport does not qualify either:
            # its address is the whole paper's feed and 12 of its 18 drops were world news.
            if src.get('filter_sport') and not src.get('sport_desk') and not is_sport(text, strict=True):
                _count_reason(stats, name, 'not_sport')
                continue
            title = headline(text)
            if is_fixture_row(title):
                if clips is not None:
                    clips[name] = clips.get(name, 0) + 1
                _count_reason(stats, name, 'fixture')
                continue
            raw_reason = _raw_pointer_reason(text)
            reason = clip_reason(title) or raw_reason
            if reason:
                if raw_reason:
                    raw_dropped.add(item_id(title))
                if clips is not None:
                    clips[name] = clips.get(name, 0) + 1
                _count_reason(stats, name, reason)
                continue
            key = norm(title)
            if arabic_letters(title) < MIN_ARABIC_LETTERS:
                _count_reason(stats, name, 'short_title')
                _count_short(stats, name)
                continue
            if len(key) < 12:
                _count_reason(stats, name, 'short_title')
                continue
            iid = item_id(title)
            item = {'id': iid, 'title_ar': title, 'published_at': at, 'source': name, 'url': url}
            if summary and len(summary) > len(title):
                # the feed's own lead. It is text the reader can use, and it is not the article: `body_from`
                # carries that difference to `label_body_kind`, so the file never calls a lead a full story.
                item['body_ar'] = summary
                item['body_from'] = 'feed_summary'
            # This desk handed us the publisher's own link, so the story is one
            # request away. Only a new line is fetched, and only inside the cap: a carried item keeps the body
            # it already has, so a busy window costs one fetch per story rather than one per build.
            if articles is not None and url and not article_container(url):
                # 2026-12-10: counted, never attempted - an attempt spent on a desk with no marker is a line that
                # a readable desk loses, and the number that cannot be fetched stays a number.
                articles['no_container_desk'] = articles.get('no_container_desk', 0) + 1
            elif articles is not None and url and body_candidates is not None:
                # The request is not spent here. One budget covers the whole build, and spending it inside this
                # per-feed loop handed the body to whichever desk was parsed first rather than to the newest
                # story - the newest headline could stay empty while an older one from an earlier feed was
                # filled. The candidates are collected now and spent newest-first once every feed is read.
                body_candidates.append((item, url))
            items.append(item)
            log_items.append({'id': iid, 'channel': name, 'published_at': at})
    order = {it['id']: i for i, it in enumerate(items)}
    items.sort(key=lambda it: it['published_at'], reverse=True)
    deep = items
    # the window is one fixed number, and every count after this line reads it: the filter, the carry, the
    # per-desk display counts and the file's own max_age_minutes
    window = choose_display_window(deep, now, prev_window_minutes)
    (stats if stats is not None else {}).setdefault('window', {}).update(window)
    # The six-hour rule is enforced here as well as stated in max_age_minutes, so the
    # served file never carries a headline older than the window whether or not the app reads the field yet. The
    # depth is not thrown away: pipeline/news_ticker_log.json keeps every item the filters accepted inside the
    # 24-hour window, and only news.json is cut to the display window and the cap.
    items = [it for it in deep if age_minutes(it['published_at'], now) <= window['minutes']]
    # about twenty posts, so a post ages out of the preview long before it leaves the six-hour window, and a source
    # that answered perfectly still loses rows that way. So every item on the previous file that is still inside the
    # window is carried, marked with carried_at, whoever published it and whether or not its source failed this run.
    # The cap bounds the file; the window decides what counts as news. A live row of the same id, or of the same
    # normalised title, is not carried twice.
    carried = []
    # The carry skips the fetch and the dedupe, never the checks. A line that fails
    # is_sport or clip_reason today leaves the file today, even if it was accepted yesterday: a check costs no
    # network request, and a filter that only ever runs once in a headline's life cannot be repaired later.
    # The carry runs the same checks the feed loop runs, so the exemption for a desk
    # whose address is a sport section has to reach both. Without this a carried line from aljazeera_sport was
    # still tested and still died as "not sport" - measured: 2 drops in the first build after the flag went in.
    strict_sources = {src['name'] for src in (feeds or [])
                      if src.get('filter_sport') and not src.get('sport_desk')}
    have = {it['id'] for it in items}
    seen_keys = {norm(it.get('title_ar') or '') for it in items}
    for old in (prev_items or []):
        if not isinstance(old, dict) or old.get('id') in have:
            continue
        # the tier the ladder settled on, not the narrow one: on a thin night the window was widened exactly
        # because the wire could not fill the strip, and a carry capped at two hours would undo that
        if age_minutes(old.get('published_at'), now) > window['minutes']:
            continue
        if old.get('id') in raw_dropped:
            continue
        # The filter also runs on what is already on the file. Without this a clip
        # that shipped before the filter existed would sit on the screen for the whole six-hour window, and a
        # channel dropped from the list would keep publishing through the carry-forward.
        if old.get('title_ar'):
            old['title_ar'] = strip_video_tag(old['title_ar'])
        reason = clip_reason(old.get('title_ar') or '')
        if reason:
            # name is resolved before the clips guard: the drop is counted per source whether or not a clip
            # counter was passed, and a name read inside the guard is a name that is missing when it is not.
            name = old.get('source') or '?'
            if clips is not None:
                clips[name] = clips.get(name, 0) + 1
            _count_reason(stats, name, reason)
            continue
        if (old.get('source') in strict_sources
                and not is_sport(old.get('title_ar') or '', strict=True)):
            name = old.get('source') or '?'
            if clips is not None:
                clips[name] = clips.get(name, 0) + 1
            _count_reason(stats, name, 'not_sport')
            continue
        key = norm(old.get('title_ar') or '')
        if key and key in seen_keys:
            continue
        # A carried line is the same line, so it gets the same cleanup - otherwise a fix
        # only reaches the strip once the old copy ages out of the window, and the hole stays on screen.
        # The rule has to run on the carry as well. Measured on the first build that
        # carried c17 (08:34:55Z): the five fixture rows were still on the file, all five with carried_at set,
        # because they were carried from a file written before the rule existed and a carried line never passes
        # a feed filter. A dropped story is dropped for good, not until it ages out.
        if is_fixture_row(old.get('title_ar') or ''):
            if stats is not None:
                _count_reason(stats, 'carry', 'fixture')
            continue
        carried.append(dict(old, carried_at=now.strftime('%Y-%m-%dT%H:%M:%SZ'),
                            title_ar=cap_title(drop_empty_brackets(safe_separators(old.get('title_ar') or '')))))
        have.add(old.get('id'))
        if key:
            seen_keys.add(key)
    # «01382b634042» shipped as «تشكيلة ريال مدريد» with seven Arsenal players
    # in it. A lineup with no team on it is withdrawn and the post is freed to be read again.
    withdrawn = withdraw_unattributed_lineups(carried)
    if withdrawn and graphic is not None:
        graphic['withdrawn_unattributed'] = graphic.get('withdrawn_unattributed', 0) + withdrawn
    if carried:
        items = items + carried
        items.sort(key=lambda it: it['published_at'], reverse=True)
    # a line the ladder had to reach for says so on itself, carried or live: the screen prints its age instead of
    # pretending the strip is two hours old when it is not. Marked here, after the carry, because a carried line
    # is on the screen and was never in `deep`.
    for it in items:
        age = age_minutes(it['published_at'], now)
        # The flag and its age travel together, on the line itself, and only past the fresh window: a line the
        # empty-window fallback reached for says how old it is instead of passing as a fresh one, and a fresh line
        # keeps the shape it always had.
        if age > FRESH_WINDOW_MINUTES:
            it['age_minutes'] = age
            it['outside_fresh_window'] = True
        if age > DISPLAY_MINUTES:
            it['past_window'] = True
    # One story is one line. This runs after the carry so a story already on the
    # file cannot come back as a second line from another desk, and before the cap so the cap is filled with
    # distinct stories instead of the same one five times.
    merged = []
    # The raw count, before one story was folded into another: the dedupe's own number means nothing without the
    # number it acted on, and "how many lines did we drop as duplicates" was answerable only by reading the code.
    if stats is not None:
        stats['items_before_dedupe'] = len(items)
    items, story_dupes = dedupe_stories(items, {src['name'] for src in (feeds or [])}, merged)
    if stats is not None:
        stats['story_dupes'] = story_dupes
        stats['video_tags_stripped'] = VIDEO_TAGS_STRIPPED[0]
    # the dedupe orders by trust to decide which line ships; the file is still newest first
    items.sort(key=lambda it: it['published_at'], reverse=True)
    items, _quotes_dropped = rank_items(items, stats)
    # every eligible line before the cap: the share rule at the end of this block reads this pool, so a line that
    # stands aside makes room for another desk's line instead of leaving the strip short
    pool = list(items)
    items = items[:MAX_ITEMS]
    # «الزوج المكرر يتختار منه النسخة اللي هتفضل فوق السقف، مش الأقدم بشكل أعمى».
    # Measured 2026-12-08 14:11Z: the dedupe kept the older copy of a story, the 240 cap trimmed it, and the
    # newer copy had already been merged away - the story left the file while a copy of it was inside the cap.
    # The rule that picks the line is not touched: if the keeper is under the cap and a copy of it is not, the
    # copy ships, carrying whatever the keeper had inherited. Two copies under the cap: the older one, as before.
    if merged:
        live = {it['id'] for it in items}
        floor = min((it['published_at'] for it in items), default='')
        rescued = False
        for cluster in merged:
            keeper = cluster['keeper']
            if keeper['id'] in live:
                continue
            for loser in cluster['losers']:
                if loser['published_at'] <= floor:
                    continue
                if keeper.get('lineup_ar') and not loser.get('lineup_ar'):
                    loser['lineup_ar'] = keeper['lineup_ar']
                    if keeper.get('lineup_team'):
                        loser['lineup_team'] = keeper['lineup_team']
                if len(keeper.get('body_ar') or '') > len(loser.get('body_ar') or ''):
                    loser['body_ar'] = keeper['body_ar']
                if keeper.get('corroborated_by'):
                    loser['corroborated_by'] = keeper['corroborated_by']
                items.append(loser)
                live.add(loser['id'])
                rescued = True
                break
        if rescued:
            items.sort(key=lambda it: it['published_at'], reverse=True)
            items = items[:MAX_ITEMS]
    # What bounds the file is the freshness window above and MAX_ITEMS; what bounds one desk is its share of the
    # strip. The share is applied to the pool rather than to the capped list, so the lines a busy desk loses are
    # replaced by the newest lines of the other desks instead of leaving the strip shorter.
    _pool_ids = {it.get('id') for it in pool}
    pool = pool + [it for it in items if it.get('id') not in _pool_ids]
    # 2026-12-11 (parent): «كل قناة تحت ١٠٪». The share was a share of MAX_ITEMS (240), so a desk could hold 24
    # lines - 16.5% of a 145-line strip - while the ceiling said 10%. Measured at 17:30Z: Akhbar_Alkora 16 of 145
    # (11%), and three channels together 44 of 145 (30%). The limit is the strip that will actually ship, so the
    # share means what it says; the raise-on-shortfall below still lifts it on a night too thin to fill the strip,
    # because a hole is worse than a wide desk.
    items = apply_source_share(pool, min(MAX_ITEMS, len(pool)), stats=stats)
    # The pictures are read last, on the file that ships, not on the list before the
    # dedupe and the cap. Measured 2026-12-08 14:11Z: twelve passes were spent and an eleven-name lineup was read
    # off GOOL53/5791, and the story it was attached to never reached the file - the dedupe keeps the older copy
    # and the 240 cap had already trimmed it. A read that cannot reach the screen is a read not worth spending.
    live_ids = {it.get('id') for it in items}
    graphic_candidates = [c for c in graphic_candidates if c['item'].get('id') in live_ids]
    # A carried post joins the queue once - only when its own text says it is a lineup, at most GRAPHIC_CARRY_MAX
    # a build, and marked so a post cannot be retried twice. The cap is unchanged: the retries count inside it.
    if graphic is not None and carried:
        for it in carried:
            if it.get('id') not in live_ids:
                continue
            title = it.get('title_ar') or ''
            if not title or len(title) >= GRAPHIC_TITLE_MAX:
                continue
            if it.get('lineup_ar') or it.get('graphic_retry_at'):
                continue
            text = ' '.join(x for x in (title, it.get('body_ar') or '') if x)
            if not lineup_caption(text):
                continue
            path = post_path(it.get('url'))
            if not path:
                continue
            graphic_candidates.append({'item': it, 'post': path, 'title': title, 'text': text, 'carried': True})
    # The order the pictures are read in, decided before a single OCR pass is spent.
    # The cap is unchanged and the filter is unchanged; only the queue is, so the requests go to the captions
    # that name a lineup instead of the ones that happened to be posted first.
    if graphic is not None and graphic_candidates:
        graphic_candidates.sort(key=lambda cand: -graphic_priority(cand['title'], cand['text']))
        carry_attempts = 0
        for cand in graphic_candidates:
            if graphic.get('attempted', 0) >= GRAPHIC_MAX_PER_BUILD:
                break
            if cand.get('carried'):
                if carry_attempts >= GRAPHIC_CARRY_MAX:
                    continue
                carry_attempts += 1
                # the mark is written before the read: a crash mid-pass must not buy the same post a second try
                cand['item']['graphic_retry_at'] = now.strftime('%Y-%m-%dT%H:%M:%SZ')
            lineup = graphic_lineup(cand['post'], names_ar or {}, graphic, caption=cand['text'])
            if not lineup:
                # A picture that promised a lineup and cannot be attributed to
                # one team says so on the item, instead of going quiet about it.
                reason = getattr(lineup, 'reason', None)
                if reason:
                    cand['item']['lineup_absent'] = reason
                    body = cand['item'].get('body_ar') or ''
                    cand['item']['body_ar'] = (((body + ' - ') if body else '') + reason)[:ARTICLE_BODY_MAX]
                continue
            graphic['with_lineup'] = graphic.get('with_lineup', 0) + 1
            item = cand['item']
            item['lineup_ar'] = lineup
            # A lineup says which team it is. One that does not cannot be
            # checked, and the carry withdraws a lineup that cannot be checked.
            item['lineup_team'] = getattr(lineup, 'team', None) or 'unknown'
            # the app draws body_ar: a lineup that lived only in a list nobody reads is not served
            # A predicted XI is published and named as predicted - «المتوقعة» in
            # the line itself, so nobody takes it for the confirmed eleven and calls the app a liar.
            label = 'التشكيلة المتوقعة من الرسم: ' if PREDICTED_WORD.search(cand['text'] or '') \
                else 'التشكيلة من الرسم: '
            if len(lineup) != GRAPHIC_XI:
                # named as short, in the line itself: the reader counts what it read, and eleven is the bar
                label = label[:-2] + ' (ناقصة: %d من %d): ' % (len(lineup), GRAPHIC_XI)
            item['body_ar'] = ((item['body_ar'] + ' - ') if item.get('body_ar') else '') + label + '، '.join(lineup)
            item['body_ar'] = item['body_ar'][:ARTICLE_BODY_MAX]
        # The reads a seeing reader left behind are applied here, after the pass that could not read the picture.
        # A read only lands on the item whose picture it was made from, and a read that fails a check leaves the
        # item `lineup_absent` and says why - the reader can be wrong, and a wrong team sheet is worse than none.
        reads = lineup_reads()
        asked = {}
        try:
            with open(LINEUP_CANDIDATES, encoding='utf-8') as fh:
                for row in (json.load(fh) or {}).get('candidates') or []:
                    if isinstance(row, dict) and row.get('post'):
                        asked[row['post']] = str(row.get('image_sha') or '')
        except (OSError, ValueError, AttributeError):
            asked = {}
        for cand in graphic_candidates:
            it = cand['item']
            if it.get('lineup_ar') or not it.get('lineup_absent'):
                continue
            read = reads.get(cand['post']) if isinstance(reads, dict) else None
            if not isinstance(read, dict):
                continue
            want = str(read.get('expected_sha') or read.get('image_sha') or '')
            if want and asked.get(cand['post']) and want != asked[cand['post']]:
                it['lineup_read_refused'] = 'the read was made on another picture'
                graphic['read_refused'] = graphic.get('read_refused', 0) + 1
                continue
            if LINEUP_REJECT.search(cand.get('text') or '') or LINEUP_REJECT.search(it.get('title_ar') or ''):
                it['lineup_read_refused'] = 'the picture is a guess or a composite, not a team sheet'
                graphic['read_refused'] = graphic.get('read_refused', 0) + 1
                continue
            names, team = lineup_from_read(read, names_ar or {})
            if not names:
                it['lineup_read_refused'] = team
                graphic['read_refused'] = graphic.get('read_refused', 0) + 1
                continue
            reason = it.get('lineup_absent') or ''
            body = it.get('body_ar') or ''
            if reason and reason in body:
                body = body.replace(' - ' + reason, '').replace(reason, '')
            it.pop('lineup_absent', None)
            it['lineup_ar'] = names
            it['lineup_team'] = team or 'unknown'
            it['lineup_read'] = 'read'
            it['body_ar'] = ((body + ' - ') if body else '') + 'التشكيلة من الرسم: ' + '، '.join(names)
            it['body_ar'] = it['body_ar'][:ARTICLE_BODY_MAX]
            graphic['read_applied'] = graphic.get('read_applied', 0) + 1
        # What is still unread becomes the next ask. Only the pictures that promised a lineup, only the ones the
        # reject words did not already settle, and never more than LINEUP_READ_MAX in one build.
        try:
            rows = lineup_candidates_from(graphic_candidates)
            with open(LINEUP_CANDIDATES, 'w', encoding='utf-8') as fh:
                json.dump({'asked_at': now.strftime('%Y-%m-%dT%H:%M:%SZ'), 'candidates': rows}, fh,
                          ensure_ascii=False, indent=1)
            graphic['asked'] = len(rows)
        except OSError:
            pass
    # A line that says «التشكيلة المتوقعة» over no lineup is the same defect as
    # a wrong one. Only the item the parent named is rewritten, and only while it has nothing to show.
    for it in items:
        if it.get('id') in LINEUP_WITHDRAWN and not it.get('lineup_ar'):
            it['title_ar'] = drop_lineup_word(it.get('title_ar') or '')
    deep_ids = {it['id'] for it in deep}
    log_items = [l for l in log_items if l['id'] in deep_ids]
    del order
    return items, log_items


def load_channel_cache(path=None):
    """{channel: {fetched_at, posts, newest, per}} from the last run. A broken file is an empty cache."""
    try:
        with open(path or CHANNEL_CACHE, encoding='utf-8') as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return {}
    rows = doc.get('channels') if isinstance(doc, dict) else None
    if not isinstance(rows, dict):
        return {}
    return {k: v for k, v in rows.items() if isinstance(v, dict)}


def save_channel_cache(cache, path=None):
    try:
        with open(path or CHANNEL_CACHE, 'w', encoding='utf-8') as f:
            json.dump({'channels': cache}, f, ensure_ascii=False)
    except OSError:
        pass


def minutes_since(stamp, now):
    try:
        t = dt.datetime.strptime(str(stamp), '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=dt.timezone.utc)
    except (TypeError, ValueError):
        return None
    return max(0.0, (now - t).total_seconds() / 60.0)


def serve_channel_from_cache(cached, now):
    """True when this channel's last read can stand in for a fetch on this build.

    Two questions, both answered from the cached read: is the read still inside CHANNEL_CACHE_MINUTES, and was
    the channel quiet when it was taken? A channel that published inside CHANNEL_ACTIVE_MINUTES is read again on
    every build, so a channel that is publishing is never delayed by the cache.
    """
    if not isinstance(cached, dict) or not cached.get('fetched_at') or cached.get('posts') is None:
        return False
    age = minutes_since(cached.get('fetched_at'), now)
    if age is None or age > CHANNEL_CACHE_MINUTES:
        return False
    newest = cached.get('newest')
    newest_age = minutes_since(newest, now) if newest else None
    return newest_age is None or newest_age > CHANNEL_ACTIVE_MINUTES


def load_video_cache(path=None):
    """{post path: True/False} from the last run. A missing or broken file is an empty cache, never a crash."""
    try:
        with open(path or VIDEO_CACHE, encoding='utf-8') as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return {}
    checked = doc.get('checked') if isinstance(doc, dict) else None
    if not isinstance(checked, dict):
        return {}
    return {k: bool(v) for k, v in checked.items()}


def save_video_cache(cache, path=None):
    """Keep the newest verdicts and drop the tail: the file is a cache, not a record."""
    try:
        keys = list(cache)[-VIDEO_CACHE_MAX:]
        with open(path or VIDEO_CACHE, 'w', encoding='utf-8') as f:
            json.dump({'checked': {k: cache[k] for k in keys}}, f, ensure_ascii=False)
    except OSError:
        pass


def post_path(url):
    """The channel/post path of a Telegram item url, or '' for anything else."""
    u = url or ''
    return u.replace('https://t.me/', '').strip('/') if u.startswith('https://t.me/') else ''


def fetch_post_video(path):
    """True/False for one post from its embed page, or None when it could not be read.

    The embed page is the owner's own test. It is opened only for a carried post
    whose verdict is not already cached - a live post's answer comes free with the preview page - so a run
    opens at most VIDEO_BUDGET of them, and never the same one twice.
    """
    try:
        return post_has_video(get('https://t.me/%s?embed=1' % path))
    except Exception:  # noqa: BLE001
        return None


VIDEO_BUDGET = 40


def count_carried_video_drops(stats, carried):
    """Count the carried items removed as videos into the same reason counters as every other drop.

    A carried item leaves the file in main(), before build() sees it, so it never passed the loop that counts
    reasons - and a run could drop a whole screen of carried videos while `reasons_by_source` said nothing.
    """
    for name, n in (carried or {}).items():
        for _ in range(int(n or 0)):
            _count_reason(stats, name, 'video')


def drop_carried_videos(prev_items, cache, budget=None):
    """(kept, {source: n}) for the items already on the file, judged by the post's own markup.

    A carried item has no verdict of its own: it was published before this filter existed or before this run
    saw it. The cache answers for anything this build has seen; the rest is opened once, inside a budget, and
    an unreadable page keeps the item rather than guessing it away.
    """
    budget = VIDEO_BUDGET if budget is None else budget
    kept, dropped = [], {}
    for old in (prev_items or []):
        if not isinstance(old, dict):
            continue
        path = post_path(old.get('url'))
        verdict = cache.get(path) if path else None
        if path and verdict is None and budget > 0:
            budget -= 1
            verdict = fetch_post_video(path)
            if verdict is not None:
                cache[path] = verdict
            time.sleep(0.4)
        if verdict:
            name = old.get('source') or '?'
            dropped[name] = dropped.get(name, 0) + 1
            continue
        kept.append(old)
    return kept, dropped


NOTE = ('Home-screen news ticker. One line per item, Arabic, newest first, no duplicates. The build reads the '
        'last 24 hours and the file carries the newest max_age_minutes of them, which is the window the screen '
        'shows; published_at is UTC ISO. source is the channel handle the post came from and url is the post '
        'itself, kept in the record and never drawn on the ticker. source_health.ok is true only when every '
        'channel and every feed answered and kept at least one item; source_health.failed names each one that '
        'did not, with its kind and state. source_health.off names every desk that is not published, with its '
        'reason, and feed_sources keeps its row with state refused and state_ar. sources and feed_sources carry '
        'one row per desk. refreshed_at is when '
        'this build ran, newest_item_at is the newest headline.')


# A desk in `not_read` says why in words. These are the fallbacks, used only when the
# row itself carries no error - a refusal, a throttle and a fetch failure arrive with their own.
NOT_READ_REASONS = {
    'stale': 'answered, and nothing it kept is inside the 360-minute display window',
    'empty': 'answered with nothing inside the 24h build window',
    'refused': 'the source refuses access and has no address that answers',
    'throttled': 'the source throttled this run',
    'blocked': 'the source answered 403: it refuses access',
    'fetch': 'the source did not answer',
    'redirect': 'redirect loop: nothing read this cycle',
    'unread': 'declared source was not read and carries no recorded state',
}


def _days_blocked(since, now=None):
    """How long a refused or blocked desk has been refused, and whether that has run long enough to need a decision.

    A refusal is not a final state, it is one that counts. Past BLOCKED_REVIEW_DAYS the
    row says `review_due`, so the desk is either dropped or given a new address instead of staying "known" until the
    end of the year. `since` is a date or a full stamp; a row with no usable start says so instead of guessing.
    """
    try:
        start = dt.datetime.strptime(str(since)[:10], '%Y-%m-%d').replace(tzinfo=dt.timezone.utc)
    except ValueError:
        return {'blocked_days': None, 'review_due': True}
    now = now or dt.datetime.now(dt.timezone.utc)
    days = max(0, (now - start).days)
    return {'blocked_days': days, 'review_after_days': BLOCKED_REVIEW_DAYS, 'review_due': days >= BLOCKED_REVIEW_DAYS}


def source_cadence_minutes(row):
    """The median gap between this source's own recent posts, in minutes, or None when it cannot be measured.

    The rhythm belongs to the source: one desk posts every ten minutes and another every three hours, and a single
    threshold for both would call the second one dead every night. Measured from the rows this build read, so it
    follows the source instead of a number in the code, and too few rows to measure is `None`, never a guess.
    """
    stamps = set()
    for it in (row or {}).get('entered') or []:
        stamp = it.get('published_at') if isinstance(it, dict) else None
        try:
            stamps.add(dt.datetime.strptime(str(stamp), '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=dt.timezone.utc))
        except (TypeError, ValueError):
            continue
    ordered = sorted(stamps)
    if len(ordered) < CADENCE_MIN_ROWS:
        return None
    gaps = sorted((b - a).total_seconds() / 60.0 for a, b in zip(ordered, ordered[1:]))
    if not gaps:
        return None
    mid = len(gaps) // 2
    return gaps[mid] if len(gaps) % 2 else (gaps[mid - 1] + gaps[mid]) / 2.0


def not_carried_channel(name, row=None):
    """Whether this channel is excluded by decision rather than failing - the one verdict both files ask.

    2026-12-11: `publish_sources` put every X row into `not_carried` whatever its `ok` and `posts` were, while the
    run report counted only the ones that actually failed. Measured on the build that served 06:25:30Z: news.json
    said fifteen X accounts were not read and the status file from the same commit said one, because fourteen of
    them had answered. Two answers about one run, from one commit, is worse than either answer being wrong, so the
    question is asked here and both files ask it.
    """
    return not (row or {}).get('ok') and bool(not_carried_kind(name, row))


def not_carried_kind(name, row=None):
    """The family a source is excluded under, or None when it is simply failing.

    One family today: the X profiles, whose names carry the `x:` prefix. The served file has said so since
    2026-12-10 (`sources_not_carried`, `sources_summary`); this is the same verdict for the report path, so the
    strip and the status file cannot tell a reader two different stories about the same fifteen sources.
    """
    if str(name).startswith('x:') or (row or {}).get('kind') == 'x':
        return 'x'
    return None


def feed_failed(name, row=None):
    """Whether this desk counts as a failure in the status file - asked once, by the report and by the row.

    2026-12-11: the report decided this with `not ok and not feed_not_carried`, while the served row decided it with
    `feed_state()`. Measured on masrawy at 11:04Z: the row said `state: failed` and the status file said
    `sources_failed: 0` with the desk counted as not carried, so the counter that warns a reader stayed still while
    a desk went dark. A desk blocked at its own address is failed even when an alternate served the strip.
    """
    row = row or {}
    if feed_not_carried(name, row):
        return False
    return (not row.get('ok')) or bool(row.get('blocked_primary'))


def feed_not_carried(name, row):
    """The reason this desk is excluded rather than failing, or None.

    Only on the answer it gave: a desk declares the codes that mean "this runner is refused", and any other answer
    is a failure. A desk excluded here is still fetched every build, so a recovery publishes on its own.
    """
    src = FEEDS_BY_NAME.get(name) or {}
    codes = src.get('not_carried_on') or ()
    if not codes:
        return None
    if (row or {}).get('status_code') in codes:
        return src.get('not_carried_why') or ('answers %s from this runner' % (row or {}).get('status_code'))
    return None


def source_health_block(now, per, feed_health, items, clips, videos, stats, prev_health=None, x_cache=None,
                        x_wire=None):
    """The served health block: one verdict, and one list of what is wrong with it.

    `ok` used to mean channels only while feeds_ok sat beside it saying the
    opposite, and a field named ok that can be true while a desk is down is a lie; so this one is true only
    when every enabled channel and every feed answered and kept an item, and `failed` names each one that did
    not, with its kind and state, so a reader never has to combine two booleans to learn whether all is well.
    """
    # `ok` was computed from "is the failed list empty", so a desk that moved from
    # one bucket to another turned the gate green without being fixed. Measured on the served file at 09:44Z:
    # alaraby_sport sat in `redirected` with items_kept 0 and newest_on_wire null, and the same block said
    # ok:true and feeds.failed:0. So the verdict is now stated positively - every PUBLISHED feed kept at least
    # one item this build - and a published feed that kept none is named in `failed` with its reason, whatever
    # bucket it came from. A desk that is off by design is named in `off`, never in `failed`.
    # The denominator is the hand-written list, not the feeds that happen to be publishing this run.
    published = list(DECLARED_FEEDS)
    # The served block is the only state this lane keeps between builds: a source whose state has not changed
    # carries its start date and its streak from the previous block, so "quiet since 13:41Z" and "empty for
    # three builds" are facts rather than something that resets every two minutes.
    _prev_rows = {}
    # `not_read` carries the throttled and blocked rows and `dead_sources` carries the ones already declared
    # dead: leaving either out would restart its streak at 1 on every build, so a dead source would fall back
    # into the live list and a block would never reach the count that makes it a block.
    for _key in ('refused_known', 'known', 'stale', 'empty', 'not_read', 'dead_sources'):
        for _r in ((prev_health or {}).get(_key) or []):
            if isinstance(_r, dict) and _r.get('name'):
                _prev_rows[_r['name']] = _r

    def _hours_since(stamp):
        try:
            _t = dt.datetime.strptime(stamp, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=dt.timezone.utc)
        except (TypeError, ValueError):
            return 0.0
        return max(0.0, (now - _t).total_seconds() / 3600.0)

    def _since(name, state):
        old = _prev_rows.get(name) or {}
        if old.get('state') == state and old.get('since'):
            return old['since']
        if state == REFUSED_KNOWN_STATE and REFUSED_KNOWN_SINCE.get(name):
            return REFUSED_KNOWN_SINCE[name]
        return now.strftime('%Y-%m-%dT%H:%M:%SZ')

    failed_rows = []
    # sources excluded by a decision rather than by a fault: named with the answer that excluded them, counted
    # apart from the failures, and never a reason for `degraded`
    not_carried_rows = []
    channel_empty_rows = []
    preview_off_rows = []
    channel_silent_rows = []
    paused_rows = []
    # the channel loop below fills this one too: a channel blocked at the build's own address is a recorded
    # state, and it has to be collected before the feeds are walked
    blocked_rows = []
    for name, row in sorted(per.items()):
        if row.get('blocked'):
            # A channel the build's own address is refused by is a recorded block, not an unexplained fault. It is
            # named with its reason, its first and last sighting and the attempts it has cost, and counted on its
            # own counter instead of reddening a gate over a door that is shut from outside the building. Measured
            # 2026-12-10 11:45Z: fifteen X profiles answered 403 in one build while the same GET answered 200 from
            # outside GitHub, and the gate went red for a fact about the runner's address.
            blocked_rows.append({'name': name, 'kind': 'channel', 'state': 'blocked',
                                 'error': row.get('error'), 'reason': row.get('reason'),
                                 'attempts': row.get('attempts'),
                                 'first_seen': row.get('first_seen'), 'last_seen': row.get('last_seen'),
                                 'checked_at': row.get('checked_at'),
                                 'since': row.get('first_seen') or _since(name, 'blocked'),
                                 'blocked_streak': int(row.get('attempts') or 1)})
            continue
        if not row.get('ok'):
            failed_rows.append({'name': name, 'kind': 'channel', 'state': 'fetch',
                                'error': row.get('error')})
            continue
        # A channel whose page came back with no post is not a success, and it is not a hard failure either:
        # measured over 50 builds on 2026-12-09, the one channel that answered empty answered empty twice and
        # carried posts in the other 48, and each of those two turned the gate red over a page that answered.
        # It is named with its own state, its own start date and a streak, counted in `degraded_counts`, and
        # only DEAD_AFTER_DAYS of silence makes it a dead source, on its own list, and that is measured in time.
        # A preview page that redirected is a closed door, not a quiet channel: it answers, it just carries no
        # post at all, and no amount of waiting changes that. It gets its own state so `empty_streak` keeps
        # meaning silence and nothing else.
        if (row.get('ok') and not row.get('preview_off')
                and _hours_since(row.get('last_post_at') or row.get('newest')) >= CHANNEL_PAUSE_HOURS):
            # two days without a post: paused by the clock, not by a name in a list. Still read every build, so
            # the first new post brings it back in the same cycle with nobody editing anything.
            paused_rows.append({'name': name, 'kind': 'channel', 'state': 'paused',
                                'posts_24h': row.get('posts_24h'),
                                'last_post_at': row.get('last_post_at') or row.get('newest'),
                                'silent_hours': round(_hours_since(row.get('last_post_at')
                                                                  or row.get('newest')), 1),
                                'since': _since(name, 'paused')})
            continue
        if row.get('ok') and not row.get('preview_off') and (row.get('posts_24h') == 0
                              or _hours_since(row.get('last_post_at') or row.get('newest'))
                              >= CHANNEL_SILENT_HOURS):
            # the page answers and carries posts, but none of them is recent: the channel is quiet, and its
            # silence is a hole in the coverage that no other row would show
            channel_silent_rows.append({'name': name, 'kind': 'channel', 'state': 'channel_silent',
                                        'posts_24h': row.get('posts_24h'),
                                        'last_post_at': row.get('last_post_at') or row.get('newest'),
                                        'since': _since(name, 'channel_silent')})
            continue
        if row.get('preview_off'):
            preview_off_rows.append({'name': name, 'kind': 'channel', 'state': 'preview_off',
                                     'error': row.get('error') or 'the preview page is off',
                                     'since': _since(name, 'preview_off')})
            continue
        # A row that does not carry the count at all is not evidence of zero, so only an explicit 0 is empty.
        if row.get('posts') == 0:
            _prev_row = _prev_rows.get(name) or {}
            _streak = (int(_prev_row.get('empty_streak') or 0) + 1
                       if _prev_row.get('state') == 'empty' else 1)
            channel_empty_rows.append({
                'name': name, 'kind': 'channel', 'state': 'empty',
                'error': 'the page answered and carried no post: preview off, or the channel is gone',
                'since': _since(name, 'empty'), 'empty_streak': _streak})

    def _row(name, row, state):
        return {'name': name, 'kind': 'feed', 'state': state,
                'newest_on_wire': row.get('newest'), 'newest_on_screen': row.get('newest_display'),
                'items_kept': row.get('items_kept'), 'items_display': row.get('items_display'),
                # An empty row says what emptied it, in the block itself, so the
                # served row and the sources screen cannot say two different things about the same desk.
                'error': row.get('error') or (None if row.get('items_display')
                                              else empty_row_reason(name, row, stats))}

    # Every declared source says what it is, in one of three buckets that add up to
    # the declared list - READ (it answered and put a line on the strip), KNOWN (a recorded state: a refusal
    # someone wrote down, or a desk that answered and had nothing new), or UNEXPLAINED (a fault nobody has
    # explained yet). A desk in KNOWN is named with its reason and is not a success; a desk in UNEXPLAINED is
    # what makes the gate red. No source may pass without saying which of the three it is.
    read_rows, known_rows, refused_rows, throttled_rows, mirror_only_rows = [], [], [], [], []
    for name in published:
        row = feed_health.get(name) or {}
        if row.get('mirror_only') and not row.get('items_kept'):
            # Every row this desk sent was a Google News mirror, and a mirror is not published: the desk is not
            # quiet, not stopped and not failing - it is excluded. Naming that in one list keeps eight desks from
            # reading as eight deaths, and keeps the size of the loss visible where a reader can count it.
            mirror_only_rows.append({'name': name, 'kind': 'feed', 'state': 'not_publishable',
                                     'reason': NOT_PUBLISHABLE_REASON.get(name) or NOT_PUBLISHABLE_AR,
                                     'mirror_rows': row.get('mirror_only'),
                                     'since': _since(name, 'not_publishable')})
            continue
        if row.get('items_display'):
            read_rows.append(name)
            continue
        if name in REFUSED_KNOWN_NAMES:
            _rr = {'name': name, 'kind': 'feed', 'state': REFUSED_KNOWN_STATE,
                   'since': _since(name, REFUSED_KNOWN_STATE),
                   'url': REFUSED_KNOWN_URL.get(name),
                   'error': REFUSED_KNOWN_REASON.get(name) or 'the source refuses access'}
            _rr.update(_days_blocked(_rr['since'], now))
            refused_rows.append(_rr)
            continue
        if not row:
            failed_rows.append({'name': name, 'kind': 'feed', 'state': 'fetch',
                                'error': 'declared source did not answer and has no recorded state'})
            continue
        if row.get('redirect'):
            failed_rows.append({'name': name, 'kind': 'feed', 'state': 'redirect',
                                'error': row.get('error') or 'redirect loop: nothing read this cycle'})
            continue
        if not row.get('ok'):
            _nc_why = feed_not_carried(name, row)
            if _nc_why:
                not_carried_rows.append({'name': name, 'kind': 'feed', 'state': 'not_carried',
                                         'error': row.get('error'),
                                         'status_code': row.get('status_code'),
                                         'why': _nc_why})
                continue
            if row.get('blocked'):
                _prev_row = _prev_rows.get(name) or {}
                _bstreak = (int(_prev_row.get('blocked_streak') or 0) + 1
                            if _prev_row.get('state') == 'blocked' else 1)
                blocked_rows.append({'name': name, 'kind': 'feed', 'state': 'blocked',
                                     'error': row.get('error'), 'since': _since(name, 'blocked'),
                                     'blocked_streak': _bstreak})
                continue
            if row.get('throttled'):
                # the streak is carried in the published block and read back on the next build, the same way
                # `since` is: the block is the only state this lane keeps between builds.
                _prev_row = _prev_rows.get(name) or {}
                _streak = (int(_prev_row.get('throttle_streak') or 0) + 1
                           if _prev_row.get('state') == 'throttled' else 1)
                throttled_rows.append({'name': name, 'kind': 'feed', 'state': 'throttled',
                                       'error': row.get('error'), 'since': _since(name, 'throttled'),
                                       'throttle_streak': _streak})
                continue
            state = 'empty' if row.get('empty') else 'fetch'
            failed_rows.append({'name': name, 'kind': 'feed', 'state': state, 'error': row.get('error')})
            continue
        # it answered and has nothing on the strip: a quiet desk, recorded as such. Not a failure, and not a
        # success either - which is why it is counted apart from `read`. One that kept nothing is `empty` until
        # the same answer has stood for EMPTY_TO_STALE_HOURS, and then it says `stale` with the same start date.
        # The wire age decides for a desk that kept nothing; for a desk that did keep rows the source's own
        # rhythm decides, below.
        _wire_age = row.get('wire_age_minutes')
        if _wire_age is None:
            _wire_age = minutes_since(row.get('newest'), now)
        if row.get('items_kept'):
            # The source published and nothing of it reached the screen. Two different facts hide in that one
            # sentence: the source has gone quiet, or the screen window is narrower than the source's rhythm.
            # `stale` is the first; the second is an ordinary quiet desk, and saying "the desk stopped" about it
            # is the screen claiming something the wire never said. With too little history to measure the
            # rhythm, the honest state is that we do not know - never `stale`.
            # The threshold never falls below the display window: a line whose age is still inside the window
            # is on the screen, and calling that desk stopped would be the file contradicting what it shows.
            # The floor is `display_minutes()` itself rather than a second 120 written here, so the two can
            # never drift apart; above the floor a desk is stale only when its silence is out of scale with its
            # own rhythm, because a fast desk quiet for a few posts is news and a slow desk quiet for the same
            # minutes is not.
            _cadence = source_cadence_minutes(row)
            if _cadence is None or _wire_age is None:
                _state = 'cadence_unknown'
            elif _wire_age > max(_cadence * CADENCE_MARGIN, display_minutes()):
                _state = 'stale'
            else:
                _state = 'quiet_on_display'
            _since_stamp = _since(name, _state)
        elif _wire_age is not None:
            _state = 'stale' if _wire_age > display_minutes() else 'empty'
            _since_stamp = _since(name, _state)
        else:
            _since_stamp = _since(name, 'empty')
            _state = 'stale' if _hours_since(_since_stamp) >= EMPTY_TO_STALE_HOURS else 'empty'
        _r = _row(name, row, _state)
        _r['since'] = _since_stamp
        if _state == 'stale' and not row.get('items_kept'):
            _r['stale_after_hours'] = EMPTY_TO_STALE_HOURS
        known_rows.append(_r)

    channels_failed = [r['name'] for r in failed_rows if r['kind'] == 'channel' and r['state'] != 'empty']
    # a dead source is named once, on its own list, instead of colouring every build for ever. Silence is
    # measured in days since the source last carried a post, never in builds: `empty_streak` rides along as
    # diagnosis, and it is not what decides.
    dead_rows = []
    for _r in channel_empty_rows:
        if _hours_since(_r.get('since')) >= DEAD_AFTER_DAYS * 24:
            _d = dict(_r)
            _d['review_after_days'] = DEAD_AFTER_DAYS
            dead_rows.append(_d)
    _dead_names = {r['name'] for r in dead_rows}
    live_channel_empty = [r for r in channel_empty_rows if r['name'] not in _dead_names]
    channels_empty = [r['name'] for r in live_channel_empty]
    feeds_failed = [r['name'] for r in failed_rows if r['kind'] == 'feed']
    throttled_feeds = sorted(r['name'] for r in throttled_rows)
    _throttled = len(throttled_rows)
    _throttle_streak_max = max([r['throttle_streak'] for r in throttled_rows] or [0])
    blocked_feeds = sorted(r['name'] for r in blocked_rows if r['kind'] == 'feed')
    # a blocked FEED and a blocked CHANNEL are two different questions: `feeds.blocked_now` counts the declared
    # desks, and the channel count travels on its own so the arithmetic over the declared list cannot move
    _blocked = len(blocked_feeds)
    # The fifteen X profiles arrive here as blocked channels, and they are the not-carried family: counted apart,
    # so `degraded` answers "is something that should work broken" and not "do we still not read X"
    _blocked_channels_not_carried = len([r for r in blocked_rows
                                         if r.get('kind') == 'channel'
                                         and not_carried_kind(r.get('name'), r)])
    _blocked_channels = len(blocked_rows) - _blocked - _blocked_channels_not_carried
    _blocked_streak_max = max([r['blocked_streak'] for r in blocked_rows if r['kind'] == 'feed'] or [0])
    # A redirect loop is named in BOTH `redirected` (why the desk is dark) and
    # `failed` (why the gate is red). Naming it only in one of them is what let it read as fine.
    redirect_rows = [_row(n, r, 'redirect') for n, r in sorted(feed_health.items()) if r.get('redirect')]
    stale_rows = [r for r in known_rows if r['state'] == 'stale']
    empty_rows = [r for r in known_rows if r['state'] == 'empty']
    # a desk that published and simply has nothing inside the display window, and a desk whose rhythm nobody can
    # measure yet: named, counted, and neither of them called stopped
    quiet_rows = [r for r in known_rows if r['state'] == 'quiet_on_display']
    cadence_rows = [r for r in known_rows if r['state'] == 'cadence_unknown']
    publishing = sum(1 for f in FEEDS if f.get('publish', True))
    # A desk that is off is off for a reason someone wrote down, and the reader
    # gets the reason, the detail and the address - not a bare 'off'.
    off_rows = [{'name': f['name'], 'name_ar': f.get('name_ar'),
                 'reason': f.get('off_reason') or 'not published by design',
                 'url': f.get('url'), 'detail': f.get('reason')}
                for f in FEEDS if not f.get('publish', True)]
    # Ok is stated against the declared list. `read` below `declared` is red whatever
    # the failed list says, so a source that moved between buckets cannot turn the gate green by leaving it.
    # the denominator is the declared list minus the desks excluded on this run's own answers: a desk we cannot
    # read from here is not a gap in the accounting, and leaving it in would make `ok` false over a decision
    _declared = len(DECLARED_FEEDS) - len(not_carried_rows)
    _read = len(read_rows)
    _known = len(known_rows) + len(refused_rows)
    _unexplained = len(feeds_failed)
    _stale = len(stale_rows)
    # The 8 Dec 11:47 decision is in force again, and this file had stopped
    # implementing it. The 12:09 wording read "every declared source is accounted for" and added `known` into
    # the sum, so a desk that answered with nothing new - `stale` - raised the number that made the gate green:
    # a silent feed improved the verdict, and `ok` never read `stale` at all. Measured on the block published at
    # 2026-12-09T01:18Z: declared 12, read 10, known 2, stale 1, ok true.
    # The verdict is the read count now: every declared feed answered AND put a line on the strip. A recorded
    # state names a feed that was not read; it is not a substitute for reading it. `stale` is carried as its own
    # count and cannot green this gate, and `declared` / `read` / `failed` ship together so the gap stays
    # arithmetic a reader can do - `not_read` states it outright.
    _refused_known = len(refused_rows)
    # the counter counts what its name says: every source whose state is empty, wherever the block names it - a
    # feed that answered with nothing new, a feed that failed with an empty page, or a channel that carried no
    # post. Measured 2026-12-09: the block said empty 0 while `failed` held a channel row with state empty.
    _empty_names = ({r['name'] for r in failed_rows if r.get('state') == 'empty'}
                    | {r['name'] for r in live_channel_empty}
                    | {r['name'] for r in empty_rows})
    _empty = len(_empty_names)
    # the gate's own sum is over declared FEEDS, so it reads the feed count and not the published one: a channel
    # that carried no post is not one of the thirteen that sum is made of, and counting it there reddened the
    # gate through arithmetic instead of through a fault
    _empty_feeds = len(empty_rows)
    # A gate that is red for ever is not a gate. `refused_known` is not a fault
    # in the gate - the desk was tried, it refused us, and the reason is written down - and `empty` is a desk that
    # answered with nothing new. Both are accounted for, and both are said out loud in `degraded` instead of being
    # spread across the red. `stale` (a desk that used to answer and went quiet) and anything unexplained stay red:
    # those are the faults, and they are the only things that may keep this false. Measured after the change:
    # declared 12 / read 11 / refused_known 1 / stale 0 / failed 0 -> ok true with degraded true.
    # A fixed 360-minute window around the clock made this gate red for desks
    # that simply close - a daily false alarm that teaches everyone to ignore the colour, and then the real one
    # passes. Measured over 405 builds (2026-12-07T17:07Z to 2026-12-09T04:53Z): 102 of them had at least one
    # `stale` desk, spread over the whole day (3am 11, 6am 12, 9am 11, 10am 10, 11am 11, 21 11, 22 12, 23 8)
    # across eight different desks, and the strip never fell below 38 items in the display window (p5 53, median
    # 240) nor had its newest item older than 54 minutes (p95 23, p99 36). So a quiet desk is that desk's rhythm,
    # not an empty app. `stale` is still counted, still named in `not_read`, and still in `degraded`; it colours
    # the gate only when the strip itself is no longer being fed - fewer than CONTENT_FLOOR_ITEMS in the window,
    # or a newest item older than CONTENT_FRESH_MIN minutes. That is the honest question: not "did every desk
    # publish in the last six hours" but "is there news to show".
    _in_window = 0
    _newest_age_min = None
    for _it in (items or []):
        _pub = _it.get('published_at')
        if not _pub:
            continue
        try:
            _at = dt.datetime.fromisoformat(str(_pub).replace('Z', '+00:00'))
        except ValueError:
            continue
        _age = (now - _at).total_seconds() / 60.0
        # the window the file actually shows: on a thin hour the ladder widens it, and a floor measured on the
        # narrow window would call a filled strip empty
        if _age <= display_minutes(stats):
            _in_window += 1
        if _newest_age_min is None or _age < _newest_age_min:
            _newest_age_min = _age
    _content_ok = (_in_window >= CONTENT_FLOOR_ITEMS
                   and _newest_age_min is not None
                   and _newest_age_min <= CONTENT_FRESH_MIN)
    _accounted = ((_read + _refused_known + _empty_feeds + _stale + _throttled + _blocked
                   + len(quiet_rows) + len(cadence_rows) + len(mirror_only_rows) == _declared)
                  and not failed_rows
                  and _unexplained == 0
                  and (_stale == 0 or _content_ok)
                  # a throttle is not a fault until it repeats: see THROTTLE_STREAK_RED
                  and _throttle_streak_max < THROTTLE_STREAK_RED
                  # a block is not weather: the same run of builds that reddens a throttle reddens it
                  and _blocked_streak_max < BLOCKED_STREAK_RED)
    # `ok` false over an empty `failed` is a block that says something is wrong and
    # names nothing, and it froze this lane for two hours: the committed file carried ok:false with failed:[],
    # the served-file contract test asserted ok == not failed, the test step gated the build, and the file that
    # would have rewritten itself was the one making the test fail. `failed` keeps meaning hard failures; every
    # declared feed that contributed nothing is named here instead, with the state it is in and the reason.
    _failed_feeds = {r['name']: r for r in failed_rows if r['kind'] == 'feed'}
    _throttled_feeds = {r['name']: r for r in throttled_rows}
    _blocked_feeds = {r['name']: r for r in blocked_rows}
    _known_states = {r['name']: r for r in known_rows + refused_rows}
    not_read_rows = []
    # an excluded desk is not absent from the strip: it is not published at all, so it belongs on its own list
    # and never in `not_read`, which is the list of sources whose absence the reader has to explain.
    _mirror_only_names = {r['name'] for r in mirror_only_rows}
    for _name in published:
        if _name in read_rows or _name in _mirror_only_names:
            continue
        if _name in _throttled_feeds:
            _r = dict(_throttled_feeds[_name])
        elif _name in _blocked_feeds:
            _r = dict(_blocked_feeds[_name])
        elif _name in _failed_feeds:
            _r = dict(_failed_feeds[_name])
        elif _name in _known_states:
            _r = dict(_known_states[_name])
            if _r.get('state') == REFUSED_KNOWN_STATE:
                _r['state'] = 'refused'
        else:
            _r = {'name': _name, 'kind': 'feed', 'state': 'unread'}
        _r['kind'] = 'feed'
        if _r.get('state') in ('refused', 'blocked'):
            _r.update(_days_blocked(_r.get('since'), now))
        # a desk in this list must say why it is here, never only that it is absent
        if not str(_r.get('error') or '').strip():
            _r['error'] = NOT_READ_REASONS.get(_r.get('state'), 'no row from this desk reached the strip')
        not_read_rows.append(_r)
    # a channel that answered with nothing belongs here too: a source that put no line on the strip is absent
    # from the strip whether it is a feed or a channel, and this list exists so that absence always says why
    not_read_rows.extend(dict(r) for r in live_channel_empty + preview_off_rows)
    # `unexplained` and `failed` were one number under two names, so a reader counted
    # the same problem twice. `failed` keeps meaning a hard failure. `unexplained` is now the only thing it can
    # honestly mean: a declared feed that reached no bucket at all - `unread` - which is a feed nobody has a
    # reason for. It reads zero on a normal build, and when it is not zero it names the feed in `not_read`.
    _unexplained_names = [r['name'] for r in not_read_rows if r.get('state') == 'unread']
    return {'checked_at': now.strftime('%Y-%m-%dT%H:%M:%SZ'),
            # what the next build reads instead of asking Google again: per desk, when its mirror was last asked
            # and what it carried. It lives in the health block because that block is the only state the builder
            # reads back from its own previous output.
            'mirror_cache': {n: v['mirror_cache_entry'] for n, v in (feed_health or {}).items()
                             if v.get('mirror_cache_entry')},
            # what the next build reads instead of asking X again: when the family was last asked, how many
            # builds ago, how many attempts the block has cost, and the error it answered with
            'x_cache': x_cache or {},
            # the counters of the worker's last round, written on every round and not only on a good one: a build
            # that read nothing from X says `x_accounts_read 0, x_accounts_refused 15, at 15:52Z` here, which is a
            # number with a time on it, where the same build used to say nothing and leave the fifteen to be guessed
            # at from a not_carried list.
            'x_wire': x_wire or {},
            'ok': _accounted,
            # A source that is declared and not working, with its reason written down,
            # is a degraded feed rather than a red gate. This says so without moving `ok`.
            'degraded': (_refused_known + _empty + _stale + _blocked + _blocked_channels + len(preview_off_rows)
                         + len(mirror_only_rows)) > 0,
            # `degraded: true` alone does not say whether that is a desk asleep
            # or a desk that has refused us for a month. One explicit counter per state, beside the verdict.
            'degraded_counts': {'refused_known': _refused_known, 'empty': _empty, 'stale': _stale,
                                # excluded by decision, counted so the arithmetic closes without colouring the
                                # warning: read + not_carried + failed is the whole declared list
                                'not_carried': len(not_carried_rows) + _blocked_channels_not_carried,
                                'throttled': _throttled, 'blocked': _blocked,
                                # a channel blocked at the build's own address is its own count: it is not a desk
                                # that went quiet, and it must not hide inside the feed number
                                'blocked_channels': _blocked_channels,
                                # a closed preview is its own count: it is not silence, and a reader who wants to
                                # know why a channel shows nothing has to be able to tell the two apart
                                'preview_off': len(preview_off_rows),
                                # a desk whose only rows were mirrors is excluded, not quiet: its own count so
                                # the size of the exclusion never hides inside another number
                                'not_publishable': len(mirror_only_rows),
                                'channel_silent': len(channel_silent_rows),
                                'paused': len(paused_rows)},
            # 2026-12-10: the builder counted the bodyless rows and kept the numbers in memory only, so every
            # reader of the file had to recount them by hand - twice in one day, once by the person who asked for
            # this counter. A number that is computed and never written down does not exist for a reader.
            'body_counts': {'no_body_posts': stats.get('no_body_posts'),
                            'no_body_articles': stats.get('no_body_articles'),
                            'no_body_unreachable': stats.get('no_body_unreachable'),
                            'articles_with_body': stats.get('articles_with_body'),
                            'body_summary': stats.get('body_summary'),
                            'body_ratio': stats.get('body_ratio')},
            # The numbers `stale` is judged against, so a reader can redo the
            # arithmetic instead of trusting a colour.
            'content': {'items_in_window': _in_window,
                        'newest_item_age_min': None if _newest_age_min is None else int(_newest_age_min),
                        'floor_items': CONTENT_FLOOR_ITEMS,
                        'fresh_min': CONTENT_FRESH_MIN,
                        'ok': _content_ok},
            'failed': failed_rows,
            # the sources this build does not carry, with the answer that excluded them. Beside `failed`, never
            # inside it: a reader who adds the two gets the sources that are not working, and a reader who wants
            # only the faults reads one list.
            'not_carried': not_carried_rows,
            # a source silent for DEAD_AFTER_DAYS days: named once, with its start date and its streak, on a
            # list the gate does not read
            'dead_sources': dead_rows,
            # One entry per declared feed that put nothing on the strip, each with the
            # state it is in - stale, refused, empty, throttled, fetch, redirect - so ok:false always arrives with
            # the desks that made it false, and a reader never has to add up counts to learn which they are.
            'not_read': not_read_rows,
            'refused_known': refused_rows,
            'stale': stale_rows,
            'quiet_on_display': quiet_rows,
            'cadence_unknown': cadence_rows,
            # every row these desks sent was a Google News mirror, so nothing of theirs can be published: one
            # list and one line, instead of eight desks reading as if they had stopped.
            'mirror_only': mirror_only_rows,
            # one line a reader can find a month from now: how many desks were served by a mirror that cannot
            # publish, and which ones. Seven of them is not one quiet desk, and the count alone says that.
            'mirror_only_desks': {
                'count': len(mirror_only_rows),
                'names': [r['name'] for r in mirror_only_rows],
                'line': ('mirror_only_desks: %d (%s)' % (len(mirror_only_rows),
                                                         ', '.join(r['name'] for r in mirror_only_rows)))
                        if mirror_only_rows else 'mirror_only_desks: 0'},
            # a channel that answered but has posted nothing for CHANNEL_SILENT_HOURS: named with its last post,
            # because "the channel went quiet" is a coverage hole and the only row that would say so
            'channel_silent': channel_silent_rows,
            # paused by the clock: quiet for CHANNEL_PAUSE_HOURS, back on its first new post
            'paused': paused_rows,
            'mirror_only_note': ('%d ديسكات مصدرها مرايا بس — مستثناة' % len(mirror_only_rows))
            if mirror_only_rows else None,
            'redirected': redirect_rows,
            # `read` counted the pages that answered, so three channels with zero
            # posts sat inside a 26/26 while ok said true. The two questions are two fields now: `fetched` is the
            # page that came back, `yielded` is the page that carried a post, and the zero is named in `empty`
            # instead of being counted as a read. `read` keeps its name for the screens that already read it and
            # now carries the yielded number, so an empty channel cannot be counted as read again.
            'channels': {'declared': len(CHANNELS), 'total': len(CHANNELS),
                         'fetched': len(per),
                         'yielded': len(per) - len(channels_failed) - len(channels_empty),
                         'read': len(per) - len(channels_failed) - len(channels_empty),
                         'empty': channels_empty, 'failed': channels_failed,
                         'preview_off': [r['name'] for r in preview_off_rows],
                         'removed': CHANNELS_REMOVED,
                         'paused_record': CHANNELS_PAUSED_RECORD},
            # the denominator follows FEEDS, so it states how many of those can publish at all: 14 total with
            # 11 publishing and 3 off by design is a different sentence from a clean 14/14.
            # `failed` and `stale` are two different faults and the counters now
            # say both. "Could not reach it" and "reached it and there was nothing new" used to share one block
            # with only the second one counted, so a reader looking at the counters could not tell a dead desk
            # from a quiet one - and the zero, which is the number that means all is well, was not printed.
            # The three numbers that have to be read together: what we said we would read, what we read, and what
            # failed. 11 of 15 with failed 0 and ok true was the block that justified itself; declared 12 beside
            # read 11 is the same hour stated honestly.
            'feeds': {'declared': _declared, 'read': _read, 'known': _known,
                      'not_read': _declared - _read,
                      'unexplained': len(_unexplained_names), 'total': len(FEEDS),
                      'publishing': publishing, 'off_by_design': len(OFF_BY_DESIGN_NAMES),
                      'failed': _unexplained, 'refused_known': len(refused_rows),
                      'stale': _stale, 'empty': len(empty_rows),
                      # two states that used to be one: a desk that published and has nothing inside the display
                      # window, and a desk whose rhythm nobody can measure yet. Neither is a stopped desk.
                      'quiet_on_display': len(quiet_rows), 'cadence_unknown': len(cadence_rows),
                      # The two throttle numbers ship beside the other counters -
                      # how many feeds were throttled in THIS build, and the longest run of consecutive builds.
                      # The first is weather, the second is the fault, and a reader must be able to see both.
                      'throttled_now': _throttled, 'throttled_streak': _throttle_streak_max,
                      'throttle_red_at': THROTTLE_STREAK_RED,
                      'blocked_now': _blocked, 'blocked_streak': _blocked_streak_max,
                      'blocked_red_at': BLOCKED_STREAK_RED,
                      'redirected': len(redirect_rows)},
            # the known states, named with their reasons: a desk here is accounted for, not working
            'known': known_rows,
            'off': off_rows,
            # The two numbers every time - how many feeds were throttled in THIS
            # build, and how many are on a run of consecutive builds. The first is weather; the second is the
            # fault. `throttle_alert` counted four throttled feeds in one build, which is the weather question
            # again and not what the gate turns on, so it is gone rather than left to mean something else.
            'throttled': throttled_feeds,
            'blocked': blocked_feeds,
            # a channel blocked at the build's own address: named with its reason and its dates, counted apart
            # from the feeds, and not a row that makes `ok` false over something the build cannot change
            'blocked_channels': [r for r in blocked_rows if r['kind'] == 'channel'],
            'carried': sum(1 for it in items if it.get('carried_at')),
            # A feature that silently does nothing looks exactly like a quiet hour.
            # attempted/skipped_no_tool say whether it ran at all, players/numbers/mapped_ar say how much of a
            # graphic was actually read.
            'graphic': (stats or {}).get('graphic') or {},
            # The same rule as the graphic - a body fetch that does nothing must say
            # so. attempted/with_body are the two numbers; unknown_desk is the Google-News eight, counted here
            # rather than passed over in silence.
            'articles': (stats or {}).get('articles') or {},
            # What the clip filter removed this run, and the category it removed
            # it under, so a file that got thinner has a stated reason instead of a quiet one. A drop inside
            # the carry-forward counts here too.
            'clips_dropped': sum(clips.values()), 'videos_dropped': sum(videos.values()),
            'story_dupes': stats.get('story_dupes', 0),
            # The two numbers a dedupe question needs together: how many lines went in, and how many the dedupe
            # folded away. One of them alone says nothing - 12 removed is a heavy hand on 40 lines and noise on
            # 300. And the floor's own count, beside the reason it was taken under, per source.
            'items_before_dedupe': stats.get('items_before_dedupe', 0),
            'filtered_short': stats.get('filtered_short', 0),
            'filtered_short_by_source': stats.get('filtered_short_by_source', {}),
            # Declared and not readable, declared and not news, declared and not a channel. Each one is a state
            # with a reason and a date, so a reader can tell "nobody asked about it" from "asked, and here is
            # the answer". None of them is counted as read and none of them is fetched.
            'unreadable': [{'name': r['name'], 'kind': 'channel', 'state': 'unreadable',
                            'reason': r.get('reason'), 'measured': r.get('measured'),
                            'subs': r.get('subs')} for r in CHANNELS_UNREADABLE],
            'excluded': [{'name': r['name'], 'kind': 'channel', 'state': 'excluded',
                          'reason': r.get('reason')} for r in CHANNELS_EXCLUDED],
            'requires_membership': [{'name': r['name'], 'kind': r.get('kind'), 'url': r.get('url'),
                                     'state': 'requires_membership', 'measured': r.get('measured')}
                                    for r in CHANNELS_REQUIRES_MEMBERSHIP],
            'dropped_by_reason': stats.get('reasons', {})}


def main(argv):
    args = set(argv[1:])
    now = now_utc()
    for a in list(args):
        if a.startswith('--now='):
            now = dt.datetime.strptime(a.split('=', 1)[1], '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=dt.timezone.utc)
    prev_items = []
    prev_health = {}
    prev_window = None
    try:
        with open(OUT, encoding='utf-8') as f:
            _prev_doc = json.load(f)
        prev_items = _prev_doc.get('items') or []
        prev_health = _prev_doc.get('source_health') or {}
        prev_window = _prev_doc.get('window_minutes')
    except (OSError, ValueError):
        prev_items = []
        prev_health = {}
        prev_window = None
    video_cache = load_video_cache()
    channel_cache = load_channel_cache()
    posts, per = {}, {}
    for name in CHANNELS:
        cached = channel_cache.get(name) or {}
        if serve_channel_from_cache(cached, now):
            posts[name] = [list(r) for r in (cached.get('posts') or [])]
            per[name] = dict(cached.get('per') or {})
            per[name]['cached'] = True
            per[name]['cache_age_min'] = int(minutes_since(cached.get('fetched_at'), now) or 0)
            continue
        try:
            html = get('https://t.me/s/%s?_=%d' % (urllib.parse.quote(name), int(time.time())))
        except Exception as e:  # noqa: BLE001
            per[name] = {'ok': False, 'error': '%s: %s' % (type(e).__name__, str(e)[:80])}
            # a failed read must not stand in for a read on the next build: the entry goes, so the next run asks
            # the page again instead of serving the last good answer as if it were this one
            channel_cache.pop(name, None)
            continue
        cdiag = {}
        parsed = parse_channel(html, cdiag)
        if not parsed and 'tgme_widget_message' not in (html or ''):
            # the page answered and it is not a preview page: t.me/s/<name> redirected to the channel page, so
            # the public page carries no post at all. That is a closed preview, not a quiet channel, and putting
            # it in the same counter as silence would state a fact the page never said.
            posts[name] = []
            per[name] = {'ok': True, 'posts': 0, 'preview_off': True,
                         'error': 'the preview page redirected to the channel page: the public page carries no '
                                  'post (preview off), so this is not a quiet channel'}
            channel_cache.pop(name, None)
            continue
        posts[name] = parsed
        # the verdict is already in this page: remembering it is what keeps the next run from opening the post
        for row in parsed:
            if len(row) > 3 and row[2]:
                video_cache[row[2]] = bool(row[3])
        # The page answering and the page carrying a post are two different facts.
        # `yielded` is the second one, and it is the one the health block counts.
        per[name] = {'ok': True, 'posts': len(parsed), 'yielded': bool(parsed),
                     'undated': cdiag.get('undated', 0),
                     'name_ar': channel_title(html),
                     # parse_channel returns the page in the order t.me prints it, oldest first, and this field
                     # read parsed[0]: it was the OLDEST post on the page. Measured 2026-12-09 11:12Z: magicoo3
                     # logged 12-08T21:40Z while its page carried a post from 08:26Z that morning. The newest
                     # post is the max, taken here before any filter, so it is what the channel posted and not
                     # what the filters kept.
                     'newest': max((r[0] for r in parsed), default=None),
                     # what the page says about the channel itself, not about what survived the filters: how
                     # many posts arrived in the last day, and when the last one was. A channel is read for its
                     # posts, so a channel posting nothing is the fact worth counting.
                     'posts_24h': sum(1 for r in parsed if age_minutes(r[0], now) <= 1440),
                     'last_post_at': max((r[0] for r in parsed), default=None)}
        # the read is kept so the next few builds can skip the request; a channel that published inside
        # CHANNEL_ACTIVE_MINUTES is read again on the next build whatever this says
        channel_cache[name] = {'fetched_at': now.strftime('%Y-%m-%dT%H:%M:%SZ'),
                               'posts': parsed, 'newest': per[name]['newest'],
                               'per': {k: v for k, v in per[name].items() if k != 'cached'}}
    # X profiles are read the way a channel is: one GET, the same cache so a quiet handle does not cost a
    # request every cycle, and the same per-source row in the health block. The source name carries the `x:`
    # prefix so a post's url is built from the handle and not from a status id.
    # The cadence is not the channel cadence: a profile that refuses the runner refuses every profile in the same
    # build, so the family is asked once every X_EVERY_BUILDS builds - or once every X_EVERY_HOURS of wall clock
    # when the builds themselves stop - and the builds in between carry the recorded block instead of spending
    # fifteen requests to learn the same thing again.
    x_due, x_prev = x_fetch_due(prev_health, now)
    # The worker's own read of the same fifteen profiles, taken before the loop so the loop has one road to a page.
    x_pages, x_wire = read_x_wire(now)
    x_from_wire = 0
    # A wire that carries pages makes the family due on this build: the cadence in x_fetch_due exists for a block,
    # and a wire that answered is the block not being there.
    if x_pages:
        x_due = True
    x_attempted, x_refused = [], []
    for handle in X_HANDLES:
        name = 'x:' + handle
        if not x_due:
            # not asked this build: the row says so, with the reason, the attempts and the dates it was measured
            per[name] = {'ok': False, 'kind': 'x', 'blocked': True, 'cached': True, 'state': 'blocked',
                         'error': x_prev.get('error') or X_BLOCK_REASON, 'reason': X_BLOCK_REASON,
                         'attempts': int(x_prev.get('attempts') or 0),
                         'first_seen': x_prev.get('first_seen'), 'last_seen': x_prev.get('last_seen'),
                         'checked_at': x_prev.get('checked_at')}
            continue
        cached = channel_cache.get(name) or {}
        if serve_channel_from_cache(cached, now):
            posts[name] = [list(r) for r in (cached.get('posts') or [])]
            per[name] = dict(cached.get('per') or {})
            per[name]['cached'] = True
            per[name]['cache_age_min'] = int(minutes_since(cached.get('fetched_at'), now) or 0)
            continue
        x_attempted.append(name)
        # the worker's page first, and x.com only when the wire carries nothing for this handle: the build runner is
        # refused and the worker is not, so asking here first spends a request to learn a fact already recorded
        html = x_pages.get(handle)
        via = 'worker'
        if html is not None:
            x_from_wire += 1
        else:
            via = 'x.com'
            try:
                html = get_x('https://x.com/%s' % handle)
            except Exception as e:  # noqa: BLE001
                per[name] = {'ok': False, 'kind': 'x', 'error': '%s: %s' % (type(e).__name__, str(e)[:80])}
                # a refusal of the address is 403 or 429; a 404 is about the handle and stays that handle's failure
                if any('HTTP Error %s' % _code in str(e) for _code in X_REFUSAL_CODES):
                    x_refused.append(name)
                channel_cache.pop(name, None)
                continue
        dx = {}
        parsed = parse_x_profile(html, dx)
        if not parsed:
            # the page answered and carried nothing: a profile that posted nothing, or a page that changed shape.
            # It is not a read, so it is not counted as one, and the cache entry goes so the next build asks.
            per[name] = {'ok': True, 'kind': 'x', 'posts': 0, 'yielded': False,
                         'undated': dx.get('undated', 0), 'via': via,
                         'error': 'the profile page answered and carried no post this time'}
            channel_cache.pop(name, None)
            continue
        posts[name] = parsed
        per[name] = {'ok': True, 'kind': 'x', 'posts': len(parsed), 'yielded': True,
                     'undated': dx.get('undated', 0), 'via': via,
                     'newest': max(r[0] for r in parsed),
                     'posts_24h': sum(1 for r in parsed if age_minutes(r[0], now) <= 1440),
                     'last_post_at': max(r[0] for r in parsed),
                     # the ceiling travels with the number: this is how many posts the page renders, so
                     # posts_24h can never exceed it and is not the account's output
                     'window_posts_max': 7}
        channel_cache[name] = {'fetched_at': now.strftime('%Y-%m-%dT%H:%M:%SZ'),
                               'posts': parsed, 'newest': per[name]['newest'],
                               'per': {k: v for k, v in per[name].items() if k != 'cached'}}
    # the two counters, counted by the worker when it has a round and by this build when it does not
    x_wire = x_wire_counters(x_wire, x_from_wire, x_refused, now)
    # One verdict for the family, written where the next build reads it. Every profile asked answering an HTTP
    # error is the block; a build where only some profiles refused is not a block at all and keeps the channel
    # cadence, so one handle that died cannot stop the other fourteen from being read.
    if not x_due:
        x_cache_state = dict(x_prev, builds_since=int(x_prev.get('builds_since') or 0) + 1)
    elif x_attempted and len(x_refused) == len(x_attempted):
        _x_stamp = now.strftime('%Y-%m-%dT%H:%M:%SZ')
        x_cache_state = {'checked_at': _x_stamp, 'builds_since': 0,
                         'attempts': int(x_prev.get('attempts') or 0) + 1,
                         'first_seen': x_prev.get('first_seen') or _x_stamp,
                         'last_seen': _x_stamp,
                         'error': per[x_refused[0]].get('error') or X_BLOCK_REASON}
        for _name in x_refused:
            per[_name].update({'blocked': True, 'state': 'blocked', 'reason': X_BLOCK_REASON,
                               'attempts': x_cache_state['attempts'],
                               'first_seen': x_cache_state['first_seen'],
                               'last_seen': x_cache_state['last_seen'],
                               'checked_at': _x_stamp})
    else:
        x_cache_state = {'checked_at': now.strftime('%Y-%m-%dT%H:%M:%SZ'), 'builds_since': 0, 'attempts': 0}
    save_channel_cache(channel_cache)
    feeds, feed_health = [], {}
    mirror_fetches = mirror_skips = list_rereads = 0
    for src in FEEDS:
        if src.get('fetch') is False:
            # A desk the site refuses is not fetched again. A 301 loop every cycle
            # buys nothing and buries the reason; the row keeps the refusal and the evidence instead.
            feed_health[src['name']] = {'ok': False, 'skipped': True, 'rows': 0,
                                        'error': src.get('reason') or 'not fetched: the source refuses access'}
            continue
        started = time.time()
        retried = False
        diag = {}
        page_fetch = None
        fallback_fetch = False
        # the attempt's own locals, initialized here: an address that refuses the runner is read at the desk's
        # declared alternate in the same run, and that path continues into the row-building code below instead of
        # leaving it with names that were never bound
        rows = None
        served_by = None
        mirror_rows = 0
        list_in_window = None
        list_fetch = None
        due, builds_since, cached = False, 0, {}
        mirror_newest_row = mirror_pub_newest_row = None
        alt_served, alt_tries = None, []
        primary_error = None
        try:
            if src.get('page_kind'):
                # A desk whose own site lists its articles is read there, and only there: its Google mirror
                # answers with nothing but mirror links, so the mirror is not a fallback here - it is the road
                # that kept the desk at zero. A page that will not load leaves the desk empty and named.
                rows = desk_pages.read_desk(src, now, diag)
                retried = False
                mirror_rows = sum(1 for r in rows if is_mirror_link(r[2] if len(r) > 2 else None))
                served_by = 'site'
                # the same two facts a list carries, for the same reason: a page that answered with nothing and
                # a page that never answered must not read the same from outside. `links` is what the page listed
                # and `opened` how many articles the reader opened, so a cap or a date-less page is visible.
                # only what this reader measured: `opened` belongs to a reader that opens articles, and a field
                # sitting there as null reads as a measurement that came back empty
                page_fetch = {k: v for k, v in
                              (('code', diag.get('code')), ('checked_at', diag.get('checked_at')),
                               ('links', diag.get('items')), ('opened', diag.get('opened')),
                               ('undated', diag.get('undated')), ('error', diag.get('error')))
                              if v is not None}
            else:
                due, cached = mirror_fetch_due(src, prev_health, now)
                builds_since = 0 if due else int(cached.get('builds_since') or 0) + 1
                if due:
                    text, retried = fetch_feed(src, now)
                    rows = parse_feed(text, src, diag)
                    mirror_fetches += 1
                else:
                    # the mirror was asked recently enough: this build reads the list (every build, one request)
                    # and falls back to the mirror only if the list does not serve. Nothing is published from a
                    # comparison - only from rows - so an empty `rows` here cannot reach the strip.
                    rows = []
                    mirror_skips += 1
                mirror_rows = sum(1 for r in rows if is_mirror_link(r[2] if len(r) > 2 else None))
                # what the mirror carried, read here and not after the list: once the list serves, `rows` is the
                # list's, and a cache built from those rows would compare the list against itself on the next
                # skipped build and reject it - a desk that publishes nothing because it was measured wrong.
                mirror_newest_row = (rows[0][0] if rows else None) if due else cached.get('newest')
                mirror_pub_newest_row = (next((r[0] for r in rows
                                               if not is_mirror_link(r[2] if len(r) > 2 else None)), None)
                                         if due else cached.get('publishable_newest'))
                served_by = 'mirror' if due else 'cached'
            list_in_window = None
            list_fetch = None
            # The list is opened when it is AHEAD of the mirror, not when the mirror is
            # old. «ميرور عمره ٢٠٠ دقيقة وليستته عمرها ١٠ دقايق = فجوة ١٩٠ دقيقة وإحنا ساكتين» - a mirror whose
            # newest row is under 360 minutes old is not stale by the absolute test and still leaves the screen
            # hours short. The list is read each build for the desks that have one (one request each) and kept
            # only when its newest row is at least LIST_AHEAD_MIN minutes newer than the mirror's and it has rows
            # inside the build window (WINDOW_H). Measured 2026-12-09 11:40Z: aljazeera_sport mirror newest 07:40Z,
            # its list 11:31Z, 3h51 apart while the mirror was 237 minutes old and passed the absolute test.
            if src.get('list_url') and src.get('list_news', True):
                ldiag = {}
                try:
                    ltext, _ = fetch_feed(dict(src, url=src['list_url']), now, ldiag)
                    lrows = parse_publisher_list(ltext, src, {})
                except Exception:  # noqa: BLE001 - a list that will not load leaves the mirror's rows in place
                    lrows = []
                # what the list answered travels with the row: a list that answered 200 with nothing and a list that
                # never answered are two different faults, and the health row used to say neither
                list_fetch = {'code': ldiag.get('code'),
                              'checked_at': ldiag.get('checked_at') or now.strftime('%Y-%m-%dT%H:%M:%SZ')}
                # a list with 500 rows all from last week is as broken as an empty one: it is judged on the rows
                # inside the window, and the number on the health row is the one that was measured
                list_in_window = sum(1 for r in lrows if age_minutes(r[0], now) <= DISPLAY_MINUTES)
                # the mirror rows that will still be on the screen after the mirror_link drop, which is the only
                # mirror the list has to beat (see list_is_ahead)
                mirror_publishable = [r for r in rows
                                      if not is_mirror_link(r[2] if len(r) > 2 else None)]
                if not mirror_publishable and cached.get('publishable_newest'):
                    # the mirror was not asked this build: the comparison runs against the newest publishable row
                    # it carried when it was last asked, and `mirror_checked_at` on the row says how old that is
                    mirror_publishable = [(cached['publishable_newest'], '', '', False)]
                if list_serves(lrows, mirror_publishable, now):
                    rows, served_by = lrows, 'list'
                elif lrows and list_fetch.get('code') == 200 and mirror_publishable:
                    # The comparison says the mirror is ahead of the list. That is a statement about the list, so
                    # the list is opened once more in this same cycle and the second answer is the one that
                    # counts: a signal that is only written down is a signal nobody acted on.
                    ldiag2 = {}
                    try:
                        ltext2, _ = fetch_feed(dict(src, url=src['list_url']), now, ldiag2)
                        lrows2 = parse_publisher_list(ltext2, src, {})
                    except Exception:  # noqa: BLE001 - a second answer that will not load leaves the first one
                        lrows2 = []
                    list_rereads += 1
                    if lrows2 and list_serves(lrows2, mirror_publishable, now):
                        rows, served_by, lrows = lrows2, 'list', lrows2
                        list_fetch = {'code': ldiag2.get('code'),
                                      'checked_at': (ldiag2.get('checked_at')
                                                     or now.strftime('%Y-%m-%dT%H:%M:%SZ')),
                                      'reread': True}
        except Exception as e:  # noqa: BLE001
            if redirect_loop(e):
                # Ok stays a statement about the fetch, and a redirect loop is the
                # address talking, not a dead desk. It is named on its own row, in its own list, with its own
                # counter, so "could not read it" and "read it and there was nothing new" stay apart.
                feed_health[src['name']] = {'ok': True, 'redirect': True, 'rows': 0,
                                            'ms': int((time.time() - started) * 1000),
                                            'error': 'redirect loop: %s - nothing read this cycle, not retried'
                                                     % (str(e)[:80] or '301')}
                continue
            primary_error = dict(feed_failure(e), ms=int((time.time() - started) * 1000))
            if src.get('alternates'):
                # An address that refuses the runner is not the desk going dark, so the desk is read at its
                # declared alternate in the same run. Measured on masrawy 2026-12-11: its own feed answers 200 from
                # outside the runner and 403 from inside it, and its Bing backup carried the same stories. The
                # refusal is kept as evidence on the row, and the status file still counts the desk as failed -
                # the strip was served, the road we meant to use was not.
                rows, alt_served, alt_tries = try_alternates(src, [], now)
                if alt_served:
                    served_by = 'alternate'
            if not alt_served:
                feed_health[src['name']] = primary_error
                if src.get('host'):
                    # Four Google News queries in the same second is what trips the
                    # throttle. Six hundred milliseconds between them is cheap next to losing the site desks.
                    time.sleep(0.6)
                continue
        # The switch is automatic. A desk whose own address answered but whose
        # newest row is older than the build window is moved to its declared alternate in the same run, and the
        # health row names which address served it. Nothing here runs for a desk that declared no alternate.
        if src.get('alternates') and served_by != 'alternate':
            rows, alt_served, alt_tries = try_alternates(src, rows, now)
        if not rows and not due and 'news.google.com' in (src.get('url') or '') and not src.get('page_kind'):
            # The list did not serve and the mirror was not asked: without this the desk would read as failed for
            # a request this build chose not to make. It is asked now, once, and the row says the fetch was the
            # fallback rather than the cadence.
            diag = {}
            text, retried = fetch_feed(src, now)
            rows = parse_feed(text, src, diag)
            mirror_rows = sum(1 for r in rows if is_mirror_link(r[2] if len(r) > 2 else None))
            mirror_newest_row = rows[0][0] if rows else None
            mirror_pub_newest_row = next((r[0] for r in rows
                                          if not is_mirror_link(r[2] if len(r) > 2 else None)), None)
            served_by = 'mirror'
            mirror_fetches += 1
            mirror_skips -= 1
            due, builds_since = True, 0
            fallback_fetch = True
        if not rows:
            # a desk that answers with nothing is a failed source, not a quiet one: these desks publish around
            # the clock, and an empty answer is what a changed section id or a bot wall looks like from here.
            # Items that all carried a date we could not read are named as that, with
            # the shape, because "no items" is what a format change looks like from here.
            feed_health[src['name']] = {'ok': False, 'rows': 0, 'ms': int((time.time() - started) * 1000),
                                        'error': feed_empty_reason(diag)}
            if page_fetch:
                feed_health[src['name']]['page_fetch'] = page_fetch
            if diag.get('shapes'):
                feed_health[src['name']]['date_shapes'] = diag['shapes'][:3]
            continue
        # The row handed to build() is the declared source with its rows, not a
        # hand-picked subset. The subset silently dropped sport_desk, so the exemption never reached the build
        # and a carried line from a sport section was still tested and still died as "not sport" - measured: 2
        # drops in the first build after the flag went in. A copy carries every flag a later rule may need.
        feeds.append(dict(src, rows=rows))
        if src.get('host'):
            time.sleep(0.6)
        row = {'ok': True, 'rows': len(rows), 'newest': rows[0][0] if rows else None,
               'lang': src.get('lang'), 'publish': bool(src.get('publish')),
               'served_by': served_by, 'mirror_only': mirror_rows,
               'ms': int((time.time() - started) * 1000)}
        if primary_error:
            # the desk's own address refused this build: the refusal is on the row beside the address that served
            # it, so "read at the backup" can never read as "the primary was fine"
            row['primary_error'] = primary_error.get('error')
            row['blocked_primary'] = bool(primary_error.get('blocked'))
            row['alternate_used'] = alt_served
            row['error'] = primary_error.get('error')
        if served_by == 'mirror' and rows and mirror_rows == len(rows):
            # The mirror is not a feed line. Every row it answers with is a Google link, and the policy drops all
            # of them, so a desk served by it publishes nothing this build. The row says it in words instead of
            # reading as a healthy desk that happened to be quiet, and `feeds_read` does not count it.
            row['mirror_only_failure'] = True
            row['error'] = 'mirror only - every row will be dropped by policy'
            if src.get('list_news') is False:
                row['policy'] = 'blocked by robots policy, 0 by design'
                row['error'] += '; blocked by robots policy, 0 by design'
        if 'news.google.com' in (src.get('url') or '') and not src.get('page_kind'):
            # how old the comparison is, on the row that was made from it: a skipped fetch is "not asked since
            # 11:20", which is a different fact from "asked and found no difference"
            checked = (now.strftime('%Y-%m-%dT%H:%M:%SZ') if due
                       else (cached.get('checked_at') or None))
            row['mirror_checked_at'] = checked
            row['builds_since_mirror'] = builds_since
            row['mirror_cache_entry'] = {'checked_at': checked, 'newest': mirror_newest_row,
                                         'publishable_newest': mirror_pub_newest_row,
                                         'builds_since': builds_since}
            if fallback_fetch:
                row['mirror_fallback'] = True
        feed_health[src['name']] = row
        if page_fetch:
            feed_health[src['name']]['page_fetch'] = page_fetch
        if list_in_window is not None:
            # the desk had a list and the row says what it held inside the window, whether it served or not: a
            # fallback can never be read as a desk that never had a list at all, and a list that served can be
            # told from one that was never opened
            feed_health[src['name']]['list_rows_in_window'] = list_in_window
        if list_fetch:
            # the code and the moment, so "the list answered with nothing" and "the list never answered" stay apart
            feed_health[src['name']]['list_fetch'] = list_fetch
        if alt_served:
            # which address actually carried the rows: the desk's own, or the alternate it moved to
            feed_health[src['name']]['served_by'] = alt_served
        if alt_tries:
            feed_health[src['name']]['alternates'] = alt_tries
        if retried:
            # the desk answered on the second try: the row says so, so a recovered 301 is not a silent one
            feed_health[src['name']]['retried'] = True
    failed_sources = [n for n, v in per.items() if not v.get('ok')] + \
                     [n for n, v in feed_health.items() if not v.get('ok')]
    clips, videos, stats = {}, {}, {}
    stats['mirror_fetch'] = mirror_fetches
    stats['mirror_skipped'] = mirror_skips
    stats['list_reread'] = list_rereads
    graphic = {}
    stats['graphic'] = graphic
    articles = {}
    stats['articles'] = articles
    names_ar = load_names_ar()
    prev_items, carried_videos = drop_carried_videos(prev_items, video_cache)
    for name, n in carried_videos.items():
        videos[name] = videos.get(name, 0) + n
    count_carried_video_drops(stats, carried_videos)
    save_video_cache(video_cache)
    body_candidates = []
    items, log_items = build(posts, now, feeds=feeds, prev_items=prev_items, failed_sources=failed_sources,
                             clips=clips, videos=videos, stats=stats, graphic=graphic, names_ar=names_ar,
                             articles=articles, prev_window_minutes=prev_window,
                             body_candidates=body_candidates)
    items, body_candidates = drop_unread_picture_rows(items, body_candidates, stats)
    fill_bodies_newest_first(body_candidates, articles, in_window=items)
    # The list that ships is the one worth spending the body budget on. build() stays
    # pure - it fetches nothing - so the backfill sits here, after the window and the cap have decided what the
    # reader will actually be able to open.
    backfill_bodies(items, articles)
    probe_publishers(articles, now=now)
    # 2026-12-10: build() trims the body it stores, but a carried row is never re-parsed, so the repeat it was
    # published with rode along - measured at 13:56Z, 2 of 114 rows still began their body with their own title and
    # both were carried. One pass over the whole window, whatever path wrote the body.
    trim_repeated_titles(items)
    label_body_kind(items, articles)
    sitemap_body(items, articles)
    label_body_kind(items, articles)
    # 2026-12-10: the counters live on the article cache and the health block reads `stats`, so the served file
    # carried body_counts with every value null - published and empty is the same as not published, which is the
    # exact defect this counter was added to end.
    body_counts_for_health(articles, stats)
    for name in per:
        per[name]['items_kept'] = sum(1 for l in log_items if l['channel'] == name)
        per[name]['clips_dropped'] = clips.get(name, 0)
        per[name]['videos_dropped'] = videos.get(name, 0)
    screen = screen_counts(items, now, doc_window(stats))
    for name in feed_health:
        feed_health[name]['items_kept'] = sum(1 for l in log_items if l['channel'] == name)
        # two windows, two numbers: items_kept counts the build window (24h) and the screen shows
        # DISPLAY_MINUTES (6h). items_display is counted on the file that ships, so a line carried from an
        # earlier build counts while it is on the strip, and the row can never say zero with a line of that desk
        # on the screen. read_display keeps this build's own count, so the log can tell a carried line from a
        # fresh one.
        on_screen = screen.get(name) or {}
        feed_health[name]['items_display'] = on_screen.get('count', 0)
        feed_health[name]['read_display'] = display_count(log_items, name, now)
        # a row with zero lines carries no timestamp, and a row with one carries both ends: `newest` is read at
        # fetch time before any filter, so it can be older than a carried line still on the strip
        feed_health[name]['newest_display'] = on_screen.get('newest')
        feed_health[name]['oldest_displayed'] = on_screen.get('oldest')
        feed_health[name]['oldest_displayed_age_minutes'] = (
            round(age_minutes(on_screen['oldest'], now), 1) if on_screen.get('oldest') else None)
        # the age of the newest line on the wire: what `state` is computed from, and the number that says a
        # desk stopped publishing even while a carried line of it is still on the strip
        feed_health[name]['wire_age_minutes'] = (
            round(age_minutes(feed_health[name]['newest'], now), 1)
            if feed_health[name].get('newest') else None)
        # Closed_since came out. Measured on the served file at 12:57Z: 0 of the 16
        # rows carried it, and nothing in this repo read it - a field with no reader is the same defect as a
        # number with no measurement. A closed desk is a `state` with an Arabic line beside it, not a date.
        feed_health[name]['clips_dropped'] = clips.get(name, 0)
        feed_health[name]['videos_dropped'] = videos.get(name, 0)
        feed_health[name]['entered'] = [{'id': l['id'], 'published_at': l['published_at']}
                                        for l in log_items if l['channel'] == name][:10]
    # A source that answered with rows and published nothing said ok:true with
    # items:0, and the owner called that a lying source_health. A publishable desk that kept no item is
    # named here as failed with the reason, so the diagnostics screen shows an empty desk as empty.
    mark_empty_desks(feed_health, stats)
    # Two different questions, two different fields. refreshed_at is when this build ran and it is
    # what the app reads to decide the strip is stale; newest_item_at is the newest headline and only feeds the item
    # display window. A file refreshed two minutes ago whose newest headline is three hours old is a healthy feed in a
    # quiet hour, so hiding on newest_item_at would blank the strip every night for no reason.
    newest = max((i['published_at'] for i in items), default=None)
    oldest = min((i['published_at'] for i in items), default=None)
    # every line on the strip carries its own age, computed here so the screen never has to trust its own clock
    for it in items:
        it['age_minutes'] = round(age_minutes(it['published_at'], now), 1) if it.get('published_at') else None
    # The picture fields are settled once, on the list that ships, after every pass that could fill one: the
    # channel loop, the article budget and the carry all write here, and the flag is read off the address rather
    # than written beside it. Then the guard refuses the write if any row cannot be read by the app.
    label_images(items)
    check_images(items)
    # The source health rides in the file the app reads. The worker serves root names
    # only, so a status file under health/ is unreachable to the app whatever it says; news.json is served and is
    # what the diagnostics screen already opens. One line per source, so a channel that stops posting is visible
    # by name instead of only as a thinner strip.
    failed = sorted(n for n, v in per.items() if not v.get('ok'))
    feeds_failed = sorted(n for n, v in feed_health.items() if not v.get('ok'))
    throttled_feeds = sorted(n for n, v in feed_health.items() if v.get('throttled'))
    blocked_feeds = sorted(n for n, v in feed_health.items() if v.get('blocked'))
    sources, not_carried, carried_x = publish_sources(per)
    sources += []  # feeds ride in their own list: the served 'sources' array stays one row per channel
    health_block = source_health_block(now, per, feed_health, items, clips, videos, stats, prev_health,
                                       x_cache=x_cache_state, x_wire=x_wire)
    feed_sources = feed_sources_rows(health_block, feed_health, stats)
    doc = {'schema': 1, 'block': 'news_ticker', 'updated_at': now.strftime('%Y-%m-%dT%H:%M:%SZ'),
           'refreshed_at': now.strftime('%Y-%m-%dT%H:%M:%SZ'),
           # Which revision's code produced these bytes. The lane builds on the tip it
           # checked out and pushes onto a newer one, so the run id alone cannot say it.
           'built_from_sha': code_sha(ROOT),
           'newest_item_at': newest,
           # the other end of the strip: the oldest line it shows and its age. A file that states only its
           # newest line hides a strip that is entirely old.
           'oldest_item_at': oldest,
           'oldest_item_age_minutes': (round(age_minutes(oldest, now), 1) if oldest else None),
           # lines on the strip past the FIRST window, not past the window this build used: the ladder may reach
           # into a wider tier on purpose, so the number says how much of the strip is older than two hours, and
           # window_used_minutes says which tier did it. It is zero on a two-hour strip and it is not a fault
           # above that - the window it is compared with is DISPLAY_MINUTES, and that never moves.
           'displayed_past_window': sum(1 for i in items
                                        if age_minutes(i.get('published_at'), now) > DISPLAY_MINUTES),
           # How much of the strip came from the empty-window fallback, and which window this build used. The
           # number is separate from `displayed_past_window` because the two answer different questions: one is
           # "how old is the strip" and the other is "how much of it is past the fresh window at all".
           'displayed_outside_fresh': sum(1 for i in items if i.get('outside_fresh_window')),
           'fresh_window_minutes': FRESH_WINDOW_MINUTES,
           'window_empty': bool((stats.get('window') or {}).get('empty_window')),
           'window_used_minutes': doc_window(stats),
           'max_age_minutes': doc_window(stats),
           # The window this build used, next to the one the app reads. Equal today,
           # and separate so a gate can say the strip was widened without parsing the items.
           'window_minutes': doc_window(stats),
           'desks_removed': DESKS_REMOVED,
           'note': NOTE,
           'source_health': health_block,
           'sources': sources,
           # how many sources this build actually reads, and what it does not carry. A count beside the list, so a
           # reader can tell a short list from a filtered one.
           'sources_read': sum(1 for s in sources if s['ok']) + carried_x,
           'sources_not_carried': not_carried,
           # the screen draws a count of what works, not a list of what failed: one line that states the sources
           # this build reads, and one collapsed line for the family it does not carry, with the names kept in the
           # block for anyone who opens it (2026-12-10, owner: fifteen rows of apology is not a status page)
           'sources_summary': sources_summary(sources, not_carried, carried_x),
           # one row per club the owner follows: what the strip shows of it, and what only a body mentions
           'club_news_24h': club_news_counts(items),
           'feed_sources': feed_sources,
           'items': items}
    log = {'run_at': doc['updated_at'], 'window_hours': WINDOW_H,
           'channels': per, 'feeds': feed_health, 'items': log_items,
           'clips_dropped': clips, 'videos_dropped': videos, 'stats': stats,
           'carried': [{'id': it['id'], 'source': it.get('source'), 'published_at': it['published_at']}
                       for it in items if it.get('carried_at')],
           'counts': {'channels_read': sum(1 for v in per.values() if v.get('ok') and v.get('posts') != 0),
                      'channels_fetched': len(per),
                      'channels_empty': sorted(n for n, v in per.items() if v.get('ok') and v.get('posts') == 0),
                      'posts_read': sum((v.get('posts') or 0) for v in per.values()),
                      'channels_failed': sorted(n for n, v in per.items() if not v.get('ok')),
                      # a desk served by its mirror only is not a read: every row it answered is dropped by
                      # policy, so counting it here is the report saying a road works when it carries nothing
                      'feeds_read': sum(1 for v in feed_health.values()
                                        if v.get('ok') and not v.get('redirect')
                                        and not v.get('mirror_only_failure')),
                      'feeds_failed': feeds_failed,
                      'feeds_redirected': sorted(n for n, v in feed_health.items() if v.get('redirect')),
                      'throttled': throttled_feeds, 'blocked': blocked_feeds,
                      'items': len(items)}}
    print('channels read %d/%d, feeds read %d/%d, items %d, failed %s %s, redirected %s' % (
        log['counts']['channels_read'], len(CHANNELS), log['counts']['feeds_read'], len(FEEDS), len(items),
        log['counts']['channels_failed'], log['counts']['feeds_failed'], log['counts']['feeds_redirected']))
    # The two counters, every build, whatever they say. A refused round and a quiet family both read as nothing in a
    # strip; these are the numbers that tell them apart, and they are printed here rather than only stored so a run
    # log answers the question without opening a file.
    print('x_accounts_read %d x_accounts_refused %d from_wire %d wire_at %s wire_age_min %s' % (
        int(x_wire.get('accounts_read') or 0), int(x_wire.get('accounts_refused') or 0), x_from_wire,
        x_wire.get('counters_at') or x_wire.get('at') or 'none',
        'none' if x_wire.get('age_min') is None else x_wire.get('age_min')))
    if '--dump' in args:
        for it in items:
            print('  %s  %s' % (it['published_at'], it['title_ar']))
    if '--write' in args:
        # the app measures this file's age by generated_utc; this writer does not go through save_feed (2026-12-13)
        from stamp_fields import generated_now
        import arabic_digits
        doc['generated_utc'] = generated_now()
        # Owner 2026-12-19 (parent 20:32 EET): "إزاي التلات حقول دول عاشوا بعد التحويل العام؟" This writer does not go
        # through save_feed (see the line above), so the conversion that lives there never ran on this file - and
        # `title_ar` is source text that arrives with Arabic-Indic digits in it. Measured that evening: 3 fields
        # survived, sources_summary.line_ar, sources_summary.not_carried_line_ar and items[].title_ar. The conversion
        # is called here, on the document, before the bytes are written.
        doc = arabic_digits.to_latin(doc)
        with open(OUT, 'w', encoding='utf-8') as f:
            json.dump(doc, f, ensure_ascii=False, indent=1)
            f.write('\n')
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        with open(LOG, 'w', encoding='utf-8') as f:
            json.dump(log, f, ensure_ascii=False, indent=1)
            f.write('\n')
        print('written %s and %s' % (OUT, LOG))
    # the run report the always() status step reads, written on every outcome so a failed build still names itself
    # A source excluded by decision is not a failure, and the report the diagnostics screen reads has to say what
    # the served file says: read 21, not carried 15, failed 0. Measured before this change: sources_failed 16 and
    # degraded true on every build, so the one warning that matters had sixteen known names in front of it.
    _not_carried_channels = sorted(n for n, v in per.items() if not_carried_channel(n, v))
    _not_carried_feeds = sorted(n for n, v in feed_health.items() if not v.get('ok') and feed_not_carried(n, v))
    _not_carried_reasons = {}
    if _not_carried_channels:
        _not_carried_reasons['x'] = X_NOT_CARRIED_WHY
    for _n in _not_carried_feeds:
        _not_carried_reasons[_n] = feed_not_carried(_n, feed_health.get(_n) or {})
    _failed_names = (sorted(n for n, v in per.items() if not v.get('ok') and not not_carried_kind(n, v))
                     + sorted(n for n, v in feed_health.items() if feed_failed(n, v)))
    _failed_reasons = {n: ((per.get(n) or feed_health.get(n) or {}).get('error')
                           or (per.get(n) or feed_health.get(n) or {}).get('reason'))
                       for n in _failed_names}
    report = {'attempt_utc': now.strftime('%Y-%m-%dT%H:%M:%SZ'), 'ok': True,
              'channels_read': log['counts']['channels_read'], 'channels_failed': log['counts']['channels_failed'],
              # a channel that answered and carried nothing is neither failed nor a source we decided not to
              # carry, so without this list it exists only in the run log: a reader who finds an account in
              # neither `failed` nor `not_carried` goes hunting a network problem that is an empty account.
              'channels_empty': log['counts']['channels_empty'],
              'feeds_read': log['counts']['feeds_read'], 'feeds_failed': log['counts']['feeds_failed'],
              'throttled': throttled_feeds, 'blocked': blocked_feeds, 'items': len(items),
              # which freshness tier this build served, and the widest age it declared: the status file is what the
              # diagnostics screen and the morning read see, and a number that lives only in news.json is a number
              # nobody can check at 06:00 without opening the strip itself
              'window_used_minutes': doc.get('window_used_minutes'),
              'max_age_minutes': doc.get('max_age_minutes'),
              'clips_dropped': sum(clips.values()),
              # the picture pass, one number per question the owner asked: how many pictures were opened, how
              # many produced a lineup, how many names the Latin reader mapped, and how many of the Arabic reads
              # the map recognised. A per-build number that nothing accumulates is why "how many pictures a day"
              # could only be estimated.
              'graphic': {'attempted': (graphic or {}).get('attempted', 0),
                          'with_lineup': (graphic or {}).get('with_lineup', 0),
                          'named': (graphic or {}).get('named_total', 0),
                          'arabic_mapped': (graphic or {}).get('arabic_mapped_total', 0)},
              # The run finished and the strip is not whole. `ok` answers "did the build complete" and always has;
              # a status file that read green over fifteen sources that answered nothing answered a question nobody
              # asked. These three carry the second answer - the flag, the count, and the reason for every source
              # that failed - so the diagnostics screen never has to guess which desk is dark or why.
              'degraded': bool((health_block or {}).get('degraded') or _failed_names
                               or throttled_feeds or blocked_feeds),
              'sources_failed': len(_failed_names),
              'failed_reasons': _failed_reasons,
              # the three numbers a reader needs to tell a short list from a filtered one, apart: what this build
              # read, what it has decided it cannot read from here, and what is actually broken. `degraded_reasons`
              # names the second of those by its own counters, so a yellow status says which source family is
              # responsible instead of leaving it to the reader to open the block.
              # the two X counters in the run report the always() status step reads, for the same reason they are
              # printed: a refused round is a number with a time on it, not a zero with nothing beside it
              'x_accounts_read': int(x_wire.get('accounts_read') or 0),
              'x_accounts_refused': int(x_wire.get('accounts_refused') or 0),
              'x_wire_at': x_wire.get('counters_at') or x_wire.get('at'),
              'sources_read': log['counts']['channels_read'] + log['counts']['feeds_read'],
              'sources_not_carried': len(_not_carried_channels) + len(_not_carried_feeds),
              'not_carried_reasons': _not_carried_reasons,
              # every counter that made the flag true, minus the one that is deliberately not a fault: a status
              # that named `not_carried` here would send the reader back to the fifteen sources this file has just
              # finished saying are not a problem
              'degraded_reasons': {k: v for k, v in
                                   (((health_block or {}).get('degraded_counts')) or {}).items()
                                   if v and k != 'not_carried'},
              # a throttle that survived the delay is a different problem from a quiet desk, so it is named in
              # the run report the diagnostics screen reads instead of being absorbed by the carried headlines.
              # A source that failed is named here too: the count and the flag say how many, this says which.
              'reason': '; '.join(_r for _r in (
                  ('throttled: %d desks answered 429 in one run even with the delay' % len(throttled_feeds)
                   if len(throttled_feeds) >= 4 else ''),
                  ('sources_failed: %d (%s%s)' % (len(_failed_names), ', '.join(_failed_names[:6]),
                                                  ', +%d more' % (len(_failed_names) - 6)
                                                  if len(_failed_names) > 6 else '')
                   if _failed_names else ''),
              ) if _r)}
    try:
        with open(REPORT, 'w', encoding='utf-8') as f:
            json.dump(report, f, ensure_ascii=False, indent=1)
    except OSError:
        pass
    return 0


# A post that opens with "watch the video" is selling the post, not reporting the
# event. A teaser is stripped wherever it leads a line, in Arabic and in English, and if what is left is a
# fragment with no actor and no action the item does not ship - a fragment is a different kind of broken.
TEASERS = (
    'بالفيديو', 'فيديو', 'شاهد الفيديو', 'شاهد', 'بالصور', 'صور',
    'إنفوجرافيك', 'انفوجرافيك', 'إنفوجراف', 'انفوجراف', 'حصريا', 'حصرياً', 'حصري',
    'in pictures', 'highlights', 'highlight', 'video', 'watch', 'photos', 'photo', 'exclusive', 'breaking',
)
# a separator that closes a label: the pipe, the colon, a dash, a chevron
SEPS = ('|', ':', '—', '»', '•')
_BOUND = r'(?=$|[\s\|\:\u2014\u2013\u00bb\u2022\-\u060c\.\!\?\*\)\(])'
_TEASER_RE = re.compile(
    r'^(?:%s)%s\s*(?:[\|\:\u2014\u2013\u00bb\u2022\-\u060c\.\!\?\*\)\(]+\s*)?'
    % ('|'.join(re.escape(x) for x in sorted(TEASERS, key=lambda x: (-len(x.split()), -len(x)))), _BOUND),
    re.I)
# a verb is what makes a line a sentence; a longer phrase that names an event reads as one too
VERBS = (
    'يفوز', 'فاز', 'يخسر', 'خسر', 'يتعادل', 'تعادل', 'يعلن', 'أعلن', 'يوقع', 'وقع', 'ينتقل', 'انتقل',
    'يشارك', 'يغيب', 'يصل', 'يواجه', 'يلعب', 'لعب', 'يهزم', 'هزم', 'ينهي', 'يستضيف', 'يفتتح', 'يكشف',
    'كشف', 'يؤكد', 'أكد', 'يرفض', 'رفض', 'يقترب', 'يجدد', 'جدد', 'يبحث', 'يخطط', 'يدرس', 'يقرر', 'قرر',
    'يستعد', 'يعود', 'عاد', 'يصاب', 'أصيب', 'يتأهل', 'تأهل', 'يطالب', 'يهاجم', 'انتقد', 'ينتقد', 'يقدم',
    'قدم', 'يبدأ', 'بدأ', 'ينشر', 'نشر', 'يكمل', 'أتم', 'يغادر', 'غادر', 'يرحل', 'رحل', 'يعتزل', 'اعتزل',
    'يمدد', 'مدد', 'يستمر',
    'wins', 'win', 'beat', 'beats', 'signs', 'signed', 'joins', 'joined', 'faces', 'face', 'returns',
    'return', 'agrees', 'agree', 'confirms', 'confirm', 'seals', 'sealed', 'scores', 'scored', 'held',
    'draw', 'draws', 'lose', 'loses', 'sacked', 'appoints', 'appoint', 'extends', 'unveils',
)


# A post that is a channel's own promo, a name card, a bare link or a follow-us
# line is not news and never enters the set. Cheaper than cleaning it afterwards, and it stops the same shape
# arriving from a wider pull every five minutes.
PROMO = ('اشترك', 'اشتركوا', 'تابعونا', 'تابعنا', 'قناتنا', 'للمزيد', 'زوروا', 'انضم الينا', 'للتواصل',
         'follow us', 'subscribe', 'join us', 't.me/', 'telegram.me/')
ROLE = '(?:صحفي|صحفية|مراسل|مراسلة|معلق|محلل|مذيع)'
_CARD_PAREN = re.compile(r'^.{0,60}\(%s\)\s*[\|»•\-—\u2192\u2193\u2935\s]*$' % ROLE)
# a bare name closed by a pipe and an arrow: the post is a card, not a sentence
_CARD_BARE = re.compile(r'^[\w\s\.\'\-]{1,40}[\|»•—\-]+\s*[\u2192\u2193\u2935]+\s*$')


def is_not_news(text):
    """True for a post that carries no news at all: a promo, a name card, a bare link, a follow-us line."""
    t = ' '.join((text or '').split())
    if not t:
        return True
    low = t.lower()
    if any(w in low for w in PROMO):
        return True
    without_links = re.sub(r'https?://\S+', '', t).strip()
    if not re.sub(r'[\W_]+', '', without_links, flags=re.UNICODE):
        return True
    card = tidy(strip_teasers(t))
    return bool(_CARD_PAREN.match(card) or _CARD_BARE.match(card))


def strip_teasers(t):
    """Drop a teaser that leads the line, with or without a separator after it.

    "بالفيديو | ريال مدريد يفوز" and "شاهد هدف بنزيما" both become the news. A teaser inside the sentence is
    describing the story - "اتحاد الكرة ينشر فيديو الواقعة" - and is left alone, which is why only the head of
    the line is ever touched, and why "حصريا" doing work inside a sentence survives.
    """
    out = ' '.join((t or '').split())
    prev = None
    while prev != out:
        prev = out
        out = _TEASER_RE.sub('', out, count=1).strip()
    return out


def reads_as_sentence(t):
    """Whether what is left after a teaser comes off still says something happened.

    A verb is the clear case. Failing that, five words or more names an event a reader can follow; two words
    left over after a strip is a fragment, and a fragment is not cleaner than a teaser.
    """
    toks = (t or '').split()
    if len(toks) < 3:
        return False
    if any(v in t for v in VERBS):
        return True
    return len(toks) >= 5


# The owner read the served file and refused it - "الاخبار دي مش تنفع", and the
# ask was news, not goal summaries and not "watch it here". The lines he was pointing at are written by
# live-match bots and by desks that tag every article with its stream, and they all share one property: the
# line's whole work is to point at a clip or a stream. So the filter runs on the headline, never on the
# source - the same channel carries a real headline a minute later - and the measured shape on the served
# file at 18:50Z was 48 of 240 lines (20%), under the point where the sources, not the filter, are the
# problem.
#   "هدف أول ل السد ضد القوة الجوية. [1-0]"  the goal alert, score in brackets
#   "هدف السد الثاني بالكامل."               the same goal, as a clip
#   "نهاية الشوط الأول [دوري أبطال آسيا ...]" a phase marker with no story in it
#   "بث مباشر مباراة الاتحاد والوصل"        a stream pointer
#   "تشكيلة الفريقين الرسمية [السد × ...]"   a lineup card that names no player
#   "الدوري الإنجليزي – الجولة 14 توتنهام 𝐕 أرسنال"  a fixture card, which the centre already carries
# A headline that uses these words inside a sentence - "هدف بنزيما يمنح ريال مدريد الفوز" - is news and is
# left alone: the patterns are anchored to the head of the line or to a bracket, not to the word alone.
ORDINALS = frozenset(('الأول', 'الاول', 'أول', 'اول', 'الثاني', 'الثانى', 'ثاني', 'ثانى', 'الثالث', 'ثالث',
                      'الرابع', 'رابع', 'الخامس', 'خامس', 'السادس', 'سادس', 'السابع', 'سابع', 'الثامن',
                      'التاسع', 'العاشر'))
PHASES = ('بداية المباراة', 'بداية المباراتين', 'بداية الشوط', 'نهاية المباراة', 'نهاية المباراتين',
          'نهاية الشوط', 'انتهاء المباراة', 'انتهاء الشوط', 'بداية المباراه', 'نهاية المباراه')
# The owner's own words - "لا شاهد ولا فيديو ولا الحوارات". «شاهد» opens a pointer
# at a clip, so it is not a headline. The exception is the eyewitness phrase, which is a person, not a video.
_SHAHED_POINTER = re.compile(
    r'(?<![\u0600-\u06ff])(?:و|ف|ب|ل)?شاهد(?:وا(?![\u0600-\u06ff])'
    r'|(?=\s*(?:\.\.|\.|:|،|\||[-–—]))'
    r'|(?=\s+(?:الفيديو|بالفيديو|الآن|الان|هنا|المباراة|المباراه)))')
_EYEWITNESS = re.compile(r'شاهد\s+عيان|شهود\s+عيان')
WATCH = ('بث مباشر', 'بث المباراة', 'القنوات الناقلة', 'القنوات الناقله', 'القناة الناقلة', 'القناه الناقله',
         'كيف تشاهد', 'كيفية مشاهدة', 'كيفية مشاهده', 'شاهد المباراة', 'مشاهدة المباراة', 'اون لاين',
         'أونلاين', 'روابط اليوم', 'بث اليوم', 'مباشر مباراة')
# A schedule is not a story. "المباريات المنقولة ليوم الثلاثاء" and "مباريات اليوم"
# are the TV guide the owner refused, and they carry none of the words that made a line look like a clip.
# The third costume of the TV guide - a graphic announcing the next fixture, which
# the listing list never caught because it never says «مباريات اليوم». Measured on the four channels that post
# them: 1 of 20 posts on RealMadridNewsHD, 1 of 19 on RealMadridWorldHD, 0 on Madrid50k and Ahly_News72 - two
# worthless items a cycle. Only a title that BEGINS with the phrase: a preview story that mentions the next
# match mid-sentence is real news and stays.
_NEXT_MATCH_CARD = re.compile(r'^(?:#\s*)?(?:المباراة القادمة|المباراه القادمه)')
# "إليكم مباريات الجولة ال 10 من بطولة الدوري المصري" is a fixtures list, and the
# listing list never had the phrase. The guard is the whole rule: a fixtures list never says نتائج, and a
# results round-up always does, so a title carrying a results word keeps its place.
# "ترتيب الدوري الإيطالي بعد الجولة 14 - I don't
# understand what that means. If you don't have it, why write the phrase at all." Five of these were on the
# strip at once, from four desks. They all say the same two things: they open with ترتيب, and they say بعد
# الجولة or بعد نهاية - a table snapshot, with the table inside an image.
_STANDINGS = re.compile(r'^(?:جدول\s+)?ترتيب\s')
# The same card on the other side of the round. «ترتيب الدوري المصري قبل الجولة العاشرة» took
# position 1 of the strip at 00:30 and the marks only knew «بعد». A standings card is a standings card whichever
# way the round is named.
_STANDINGS_MARKS = ('بعد الجولة', 'بعد نهاية', 'بعد نهايه', 'قبل الجولة', 'قبل نهاية', 'قبل نهايه')
# the index a bulletin carries: «(3)», «07-12-2026», «7/12/2026»
_BULLETIN_INDEX = re.compile(r'[\(\[]\s*\d{1,3}\s*[\)\]]|\d{1,2}\s*[-/]\s*\d{1,2}\s*[-/]\s*\d{2,4}')
ROUND_FIXTURES = ('مباريات الجولة', 'مباريات الدور', 'مباريات الأسبوع')
RESULT_WORDS = ('نتائج', 'أهداف', 'اهداف', 'ملخص', 'ترتيب')
LISTINGS = ('المباريات المنقولة', 'مباريات اليوم', 'مواعيد المباريات', 'مواعيد مباريات', 'جدول المباريات',
            'جدول مباريات', 'برنامج المباريات', 'مباريات الغد', 'مباريات الأسبوع', 'حصاد مباريات')
# The ticker is the present. A post about a 2025 shirt, "آخر مرة" or "في مثل هذا
# اليوم" is archive, and an archive line crowds out a live one.
ARCHIVE = ('آخر مرة', 'اخر مرة', 'ذكريات', 'في مثل هذا اليوم', 'أرشيف', 'ارشيف', 'موسم 2025', 'موسم 2024')
_OLD_YEAR = re.compile(r'(?<![0-9])(20[0-2][0-5])(?![0-9])')
SCORE_IN_BRACKETS = re.compile(r'\[\s*\d+\s*[-–]\s*\d+\s*\]|\[\s*\d+\s*\]\s*\[\s*\d+\s*\]')
CLIP_TAIL = re.compile(r'(?:بالكامل|إعادة الهدف|الإعادة|الاعادة)\s*[\.\!\s]*$')
FIXTURE = re.compile(r'^(?:الدوري|دوري|كاس|كأس|بطولة)\S*[^\n–—]{0,40}?(?:–|—|-)\s*الجولة\s*'
                    r'(?:\d+|الأولى|الاولى|الثانية|الثالثة|الرابعة|الخامسة|السادسة|السابعة|الثامنة|التاسعة|العاشرة)'
                    r'\s*[\.\!]?$')
FIXTURE_MARKS = ('𝐕', '⃣')
_LIVE_WORD = re.compile(r'(?<![\u0600-\u06ff])لايف(?![\u0600-\u06ff])')


# Twenty-seven sources cover the same dozen stories. Two desks word the same
# event differently - "ليلة سوداء للعميد.. الاتحاد يخسر برباعية أمام الوصل" and "الوصل يزيد أوجاع الاتحاد
# برباعية" - and a text match on the headline never sees it. So a story is compared as a bag of words: a
# Jaccard overlap of at least half, with at least four words in common, is one story. Measured on the served
# file at 19:13Z (240 lines): 10 clusters, 11 lines removed, and every cluster checked by hand was the same
# event. Two different teams in one competition share too few of the other words to merge at this bar.
STORY_STOP = frozenset(('من', 'في', 'على', 'الى', 'عن', 'مع', 'بعد', 'قبل', 'هذا', 'هذه', 'ذلك', 'التي', 'الذي',
                        'كما', 'بين', 'ضد', 'خلال', 'حتى', 'او', 'و', 'ثم', 'قد', 'لا', 'ما', 'هو', 'هي', 'ان',
                        'أن', 'إن', 'كل', 'يوم', 'اليوم', 'علي', 'الي', 'تحت', 'عبر', 'حول'))
STORY_SHARED = 4
# "الجولة الثالثة" and "الجولة الرابعة" are two rounds of a cup, and the ordinal is the only word that says so
STORY_ORDINALS = frozenset(' '.join(ORDINALS).replace('أ', 'ا').replace('ى', 'ي').split())
STORY_JACCARD = 0.5
# the press desk keeps the line over a reposting channel, and an earlier line beats a later one at the same tier
TRUST = {'feed': 1, 'telegram': 0}


def story_tokens(title):
    """The words a headline is about: no diacritics, no connectors, one spelling of alef, ya and ta marbuta."""
    t = _DIACRITIC.sub('', title or '').replace(TATWEEL, '')
    t = t.replace('أ', 'ا').replace('إ', 'ا').replace('آ', 'ا').replace('ى', 'ي').replace('ة', 'ه')
    words = re.findall(r'[0-9a-z\u0600-\u06ff]+', t.lower())
    # a one-letter word is a connector and says nothing; a number says everything - the round, the score, the
    # year - so a digit token is kept whatever its length, and two different numbers keep two stories apart
    # a one-letter word is a connector and says nothing; a number says everything - the round, the score, the
    # year - so a digit token is kept whatever its length, and two different numbers keep two stories apart
    return {w for w in words if w.isdigit() or (w not in STORY_STOP and len(w) > 1)}


# "the strip takes whatever is in news.json in order. He wants it to choose."
# Three rules, and only three - the owner's own numbers, not a taste model:
#   a. at most 2 lines from any one desk in the first 12
#   b. a story two or more desks carry outranks a single-desk item of the same hour
#   c. a «Name:» line is never in the first 5, and no more than 15% of the file
# Relevance weighting is deliberately absent: that is the owner's taste to set, not ours to guess.
HEAD = 12
PER_SOURCE_HEAD = 2
QUOTE_FREE_HEAD = 5
QUOTE_CAP = 0.15
_QUOTE_LEAD = re.compile(r'^[\u0621-\u064A][\u0621-\u064A\s\.]{1,24}:')
# A name with a job behind it walks past a 24-character lead - «عصام عبد الفتاح، رئيس
# لجنة الحكام: ...» sat at position 1 in three builds running. So a longer lead counts when it names a role, and
# does not count when it already contains two headlines of its own («مدرب الأهلي السابق.. تقارير: ...» is news).
_ROLE_WORDS = ('مدرب', 'رئيس', 'لاعب', 'نجم', 'حارس', 'وكيل', 'مدير', 'عضو', 'حكم', 'خبير', 'مصدر',
               'معلق', 'محلل', 'صحفي', 'مهاجم', 'قائد', 'سفير')


def is_quote_lead(title):
    """«بن جاكوبز: ...» - a person talking, which is what the owner called less news than the event itself."""
    t = title or ''
    if _QUOTE_LEAD.match(t):
        return True
    lead = t.split(':', 1)[0] if ':' in t else ''
    if not (3 <= len(lead) <= 60) or '..' in lead:
        return False
    return any(w in lead for w in _ROLE_WORDS)


def rank_items(items, stats=None):
    """(items, dropped): the owner's three rules, applied to the order rather than to a score."""
    def hour(it):
        return (it.get('published_at') or '')[:13]

    def corr(it):
        # a line that reads as a listing earns no corroboration bonus: two desks carrying a fixture card is still
        # a fixture card, and the bonus would lift it over real news
        if clip_reason(it.get('title_ar')) == 'listing':
            return 0
        return len(it.get('corroborated_by') or ())

    ranked = sorted(items, key=lambda it: (hour(it), corr(it), it.get('published_at') or ''), reverse=True)
    # the head is filled position by position, so a desk that is capped cannot reappear at position 11 just
    # because the lines it was skipped for are counted as "after the head"
    head, pool, per_source = [], list(ranked), {}
    while len(head) < HEAD:
        progressed = False
        for it in list(pool):
            if len(head) >= HEAD:
                break
            src = it.get('source')
            if per_source.get(src, 0) >= PER_SOURCE_HEAD:
                continue
            if len(head) < QUOTE_FREE_HEAD and is_quote_lead(it.get('title_ar')):
                continue
            # second lock: whatever the markers miss, a line the filter reads as a listing never takes a head slot
            if clip_reason(it.get('title_ar')) == 'listing':
                continue
            head.append(it)
            per_source[src] = per_source.get(src, 0) + 1
            pool.remove(it)
            progressed = True
        if not progressed:
            break
    ordered = head + pool
    budget = int(len(ordered) * QUOTE_CAP)
    kept, quotes, dropped = [], 0, 0
    for it in ordered:
        if is_quote_lead(it.get('title_ar')):
            if quotes >= budget:
                dropped += 1
                continue
            quotes += 1
        kept.append(it)
    if stats is not None:
        stats['rank'] = {'head_sources': dict(per_source),
                         'head_corroborated': sum(1 for it in head if corr(it)),
                         'quote_leads': quotes,
                         'quote_dropped': dropped}
    for it in kept:
        it.pop('corroborated_by', None)
    return kept, dropped


def dedupe_stories(items, feed_names=(), merged=None):
    """(kept, removed): one line per story, the more trusted source first and the earliest line at a tie.

    The order is the rule: sort by tier, then by the post's own time, and let the first line of a cluster be
    the one that ships. That is the owner's rule - the older line from the more trusted source - expressed as
    the order the comparison runs in rather than as a rule applied afterwards.
    """
    feed_names = set(feed_names or ())

    def tier(it):
        return TRUST['feed' if it.get('source') in feed_names else 'telegram']
    ordered = sorted(items, key=lambda it: (-tier(it), it['published_at']))
    clusters, kept, removed = [], [], 0
    for it in ordered:
        tk = story_tokens(it['title_ar'])
        hit = None
        for c in clusters:
            shared = len(tk & c['tk'])
            # a number that disagrees is a different story: "فريق 5" and "فريق 6" are two matches, and so are
            # two rounds of a cup. A number on one side only is an addition, not a conflict.
            a_num = {w for w in tk if w.isdigit()}
            b_num = {w for w in c['tk'] if w.isdigit()}
            a_ord = {w for w in tk if w in STORY_ORDINALS}
            b_ord = {w for w in c['tk'] if w in STORY_ORDINALS}
            # a number or an ordinal that disagrees is a different story; one on a single side is an addition
            if (a_num and b_num and a_num != b_num) or (a_ord and b_ord and a_ord != b_ord):
                continue
            if shared >= STORY_SHARED and shared / len(tk | c['tk']) >= STORY_JACCARD:
                hit = c
                break
        if hit:
            if merged is not None:
                merged.append({'keeper': hit['item'], 'losers': [it]})
            # A lineup the picture reader pulled off the copy that loses the dupe is
            # still that story's lineup. Measured the same day: GOOL53/5791 (a Barcelona XI read as 9 names, 7 of
            # them in the app's map) lost to Akhbar_Alkora/239383 and the lineup died with it - the reader worked
            # and the served file showed nothing, which is worse than a reader that does not work. The rule that
            # picks the line is not touched; the keeper inherits what the loser had.
            keeper = hit['item']
            if it.get('lineup_ar') and not keeper.get('lineup_ar'):
                keeper['lineup_ar'] = it['lineup_ar']
                if it.get('lineup_team'):
                    keeper['lineup_team'] = it['lineup_team']
            if len(it.get('body_ar') or '') > len(keeper.get('body_ar') or ''):
                keeper['body_ar'] = it['body_ar']
            hit['members'].append(it['id'])
            hit['sources'].add(it.get('source'))
            removed += 1
        else:
            clusters.append({'tk': tk, 'members': [it['id']], 'sources': {it.get('source')}, 'item': it})
            kept.append(it)
    # "a story two or more desks carry outranks a single-desk item of the same hour".
    # The merge already knows who carried it, so the count is recorded here and read by rank_items.
    for c in clusters:
        if len(c['members']) > 1:
            c['item']['corroborated_by'] = sorted(x for x in c['sources'] if x)
    return kept, removed


# A number that looks like a year is not always a year. "شتم مورينيو بكلمة عمرها
# 2000 عام" is today's story and was dropped as archive; dropping a real headline is worse than keeping an old
# one, because the strip is then short and nobody knows why. A year counts as archive only when nothing after
# it says "عام" or "سنة" or "أعوام", and when it does not open a "منذ ... ولحد" range.
_AGE_AFTER = re.compile(r'\s*(?:عام|عاما|عامًا|سنة|سنوات|أعوام)')
_RANGE_AFTER = re.compile(r'لحد|حتى الآن|حتي الان')


def _year_reads_as_archive(t):
    for m in _OLD_YEAR.finditer(t):
        if _AGE_AFTER.match(t[m.end():m.end() + 14]):
            continue
        before = t[max(0, m.start() - 8):m.start()]
        if re.search(r'(?:منذ|من)\s*$', before) and _RANGE_AFTER.search(t[m.end():]):
            continue
        return True
    return False


# A broadcast schedule is the TV guide even when its words sit on the second or
# third line of the post - headline() keeps the first Arabic line, so a card that says «جدول البث» further down
# looks like a bare competition line. Measured on OWSR_3: 2 of 16 posts carry one of these in the raw text, and
# only one of them was caught, by «القنوات الناقلة» in the line that survived.
_BROADCAST_MARKERS = ('جدول البث', 'جدول بث', 'جدول القنوات', 'مواعيد البث', 'مواعيد بث', 'ترددات القنوات')


def _raw_pointer_reason(text):
    """A pointer that the teaser strip already took out of the headline.

    headline() deletes a leading «شاهد..» as decoration, so by the time clip_reason sees the line the word is
    gone and a «شاهد» post would publish as a plain headline. The owner said those items should not be in the
    file at all, so the raw line is checked before the decoration comes off.
    """
    t = ' '.join(_bare(re.sub(r'[\u200b-\u200f\u061c\u202a-\u202e\ufeff]', ' ', text or '')).split())
    if _SHAHED_POINTER.search(t) and not _EYEWITNESS.search(t):
        return 'watch'
    if any(m in t for m in _BROADCAST_MARKERS):
        return 'listing'
    return None


def clip_reason(title):
    """Why this line is a pointer at a clip or a stream rather than a headline, or None.

    Returns a short category so the run log can say what the filter took, not only how much: a file that
    loses twenty percent and names no reason reads as a broken source, and the reason is the whole point.
    """
    # a zero-width space in front of a lineup card is invisible on the screen and would hide the pattern here:
    # "\u200b تشكيلة الفريقين" shipped once because of it
    t = ' '.join(_bare(re.sub(r'[\u200b-\u200f\u061c\u202a-\u202e\ufeff]', ' ', title or '')).split())
    if not t:
        return None
    if SCORE_IN_BRACKETS.search(t):
        return 'score'
    if CLIP_TAIL.search(t):
        return 'clip'
    if any(p in t for p in PHASES):
        return 'phase'
    if _SHAHED_POINTER.search(t) and not _EYEWITNESS.search(t):
        return 'watch'
    if any(w in t for w in WATCH) or _LIVE_WORD.search(t):
        return 'watch'
    if _NEXT_MATCH_CARD.match(t):
        return 'listing'
    if _STANDINGS.match(t) and any(m in t for m in _STANDINGS_MARKS):
        return 'listing'
    # Two more costumes, both markers rather than shapes. A fixture card that says
    # «مباراة فريقي ... الأسبوع 20» is the round-fixtures family in a different costume, and «حساب النادي عبر» is
    # a channel's own card boilerplate the way «جدول البث» was - the card rides in behind it.
    if 'مباراة فريقي' in t and ('الأسبوع' in t or 'الجولة' in t):
        return 'listing'
    if 'حساب النادي عبر' in t:
        return 'listing'
    # "newspaper covers and bulletin indices are cards, and they come in costumes."
    # A cover is a cover. A bulletin is a table of contents, and what makes it one is the index it carries - a
    # bracketed number or a date - so the shape is «نشرة» plus that, not the literal line we saw tonight.
    if 'غلاف صحيف' in t:
        return 'listing'
    if 'نشرة' in t and _BULLETIN_INDEX.search(t):
        return 'listing'
    # the queue's third entry: a fixture line that names no round («اليوم يلعب ... مرحلة الدوري 6»), and a desk's
    # own index of several stories («ملف يلا كورة.. أ.. ب.. ج»). Both are cards in a costume the markers missed.
    if 'اليوم يلعب' in t:
        return 'listing'
    if t.startswith('ملف') and t.count('..') >= 2:
        return 'listing'
    if (any(p in t for p in ROUND_FIXTURES)
            and not any(g in t for g in RESULT_WORDS)):
        return 'listing'
    if any(w in t for w in LISTINGS):
        return 'listing'
    if any(w in t for w in ARCHIVE) or _year_reads_as_archive(t):
        return 'archive'
    if t.startswith(('تشكيلة الفريقين', 'تشكيله الفريقين')):
        return 'lineup'
    m = re.match(r'^هدف\s+(\S+)', t)
    if m and m.group(1).strip('.،:') in ORDINALS:
        return 'goal'
    if re.match(r'^هدف\b', t) and re.search(r'(?:ضد|في مرمى)\b', t):
        return 'goal'
    if any(x in t for x in FIXTURE_MARKS) or (FIXTURE.match(t) and not any(v in t for v in VERBS)):
        return 'fixture'
    return None


if __name__ == '__main__':
    sys.exit(main(sys.argv))
