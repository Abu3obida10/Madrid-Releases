#!/usr/bin/env python3
"""Fill match channels and commentators from the live-feed.net TV guide.

Why this source: goal.com/ar's daily table is the only listing `refresh_channels.py` reads, and it
covers a handful of competitions. The TV guide at https://live-feed.net/tv-guide is a server-rendered
per-match listing - one page, every match of the day, each row naming the broadcaster and, where the
page knows it, the commentator and the satellite transponders. One GET covers a whole day, so it is
cheap enough to ride the publisher's cycle.

The other URL the owner sent, https://liveonsat.com/quickindex.html, is NOT fetched here: every
non-browser request comes back HTTP 403 behind a Cloudflare interstitial (measured 2026-12-07 01:05Z
with four user agents, http and https, with and without www). A page that only answers a browser
cannot live inside a urllib cycle, so the pick is the guide that does.

Rules this module follows, all of them the parent's:
  * one GET per round, and a written line per round in pipeline/channel_listing_fetch_log.json;
  * a row maps to a fixture only when the DATE, BOTH TEAM NAMES and the KICKOFF TIME agree. Kickoff is
    the hard gate (SITE_UTC_OFFSET below, +/-KICK_TOLERANCE_MIN of drift): nothing outside that window is
    ever offered to the matcher, so a row can never be attached to a fixture at another time. Inside the
    window the identity is `fixture_match.pick`'s decision and nothing else - both names, the competition
    separating two fixtures at one minute, and a refusal when the row's own competition label puts the
    candidate in another competition. This module scores no name itself. A row that cannot be mapped is
    dropped with a reason and written down - never guessed onto the nearest fixture with the same kickoff;
  * nothing is invented: a row gets a channel only when the page names one for that specific match,
    copied verbatim, with the page URL and the read time on the row;
  * goal.com/ar wins. When the published row already names a channel and the guide names a different
    one, the published value stays the value the app reads and the disagreement is written onto the row
    with both values and both sources. The second source never overwrites the first silently.
  * publishing is allowed, and it is the owner's decision, not this module's. Owner 2026-12-11: "استخدم كل
    المصادر، مفيش أي شروط نهائي" - the program is private and runs on his own device, so a row this guide
    alone names is published to the public Madrid-Releases repository like any other row. Measured
    2026-12-18 on the published match_channels.json (generated_utc 2026-12-18T01:30:35Z, sha 6ac7c85e08):
    1,425 of 1,902 pairs name live-feed.net/tv-guide as their only source, and that is allowed. The one
    limit that stands is his too: no source behind a protection or a login. This guide answers a plain
    GET (200, no interstitial, no cookie), which is why it is the one this module reads.

This module writes `channel_listing_layer.json` (its own file). It never writes match_channels.json
except through `apply_layer`, which the publisher calls inside refresh_channels.py - the same contract
`ys_channel_layer` has, because match_channels.json has exactly one writer (docs/publishing-rules.md).

Usage:
  channel_listing_layer.py --fetch            one GET, build the layer for the day
  channel_listing_layer.py --fetch --page FILE --date YYYY-MM-DD   replay a saved page (no network)
  channel_listing_layer.py --apply            merge the layer into match_channels.json (no network)
  channel_listing_layer.py --apply --dry-run  print what would change, write nothing
  channel_listing_layer.py --report           what the layer would add, against the published file
"""
import datetime as dt
import difflib
import html
import json
import os
import re
import sys
import time
import unicodedata
import urllib.request

import commentator_lane  # noqa: E402  (one owner for a commentator, and the lane that named it)
import fixture_match  # noqa: E402  (one owner for a match's identity, and the lane that named it)
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ar_text as ar  # noqa: E402  the one Arabic fold
import channel_name_key as _nk  # noqa: E402  one key for a channel name, and the platform suffix it strips
from net_url import quote_url  # a url that carries text is quoted before it reaches the network

ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CHANNELS = os.path.join(ROOT, 'match_channels.json')

# Owner 2026-12-11 (parent): this lane is retired. The site it reads is not a listing source we keep, so it no
# longer fetches and no longer applies. A value it already put on a published row is not deleted in silence: it
# stays where it is and is marked unverified, so a reader sees where it came from and that we no longer stand
# behind it. Nothing here names the site again beyond the label the published rows already carry.
RETIRED = True
RETIRED_REASON = 'a listing lane we retired on 2026-12-11 is the only witness for this value'
OURS_RE = re.compile(r'live-feed\.net|tv-?guide', re.I)


def pair_is_this_lane(pair):
    """True when this lane is the only witness for the pair: no other source on it names the same value."""
    if not isinstance(pair, dict):
        return False
    srcs = [str(s) for s in (pair.get('sources') or []) if str(s).strip()]
    tags = [t for t in (pair.get('tags') or []) if isinstance(t, dict)]
    if not srcs:
        return bool(tags) and all(t.get('origin') == 'tvguide' for t in tags)
    return all(OURS_RE.search(s) for s in srcs)


def retire_published_values():
    """Mark every published value this lane is the only witness for, and write the file once.

    The alternative - dropping the pairs - would delete a channel that may well be right, and a reader could not
    tell a retired value from a value we still hold. The mark says which it is, on the row, by name.
    """
    pub = load(CHANNELS, None)
    if not pub or 'matches' not in pub:
        print('channel listing lane retired: no published file to mark')
        return 0
    marked = rows_with_a_value = 0
    for row in pub['matches']:
        mine = [p for p in (row.get('pairs') or [])
                if str(p.get('channel') or '').strip() and pair_is_this_lane(p)]
        if not mine:
            continue
        rows_with_a_value += 1
        for p in mine:
            if p.get('source_retired') and p.get('channel_unverified'):
                continue
            p['source_retired'] = SOURCE_NAME
            p['channel_unverified'] = True
            p['channel_unverified_reason'] = RETIRED_REASON
            marked += 1
        for b in row.get('broadcasts') or []:
            if any(channel_key(b.get('channel')) == channel_key(p.get('channel')) for p in mine):
                b['channel_unverified'] = True
                b['channel_unverified_reason'] = RETIRED_REASON
    if marked:
        pub['updated'] = stamp()
        write(CHANNELS, pub)
    print('channel listing lane retired: %d published row(s) carry a value this lane is the only witness for, '
          '%d pair(s) marked unverified' % (rows_with_a_value, marked))
    return marked

LAYER = os.path.join(ROOT, 'pipeline', 'channel_listing_layer.json')
# The layer lives under pipeline/, not at the repo root: `file_manifest_guard.py` fails a cycle when a root
# .json is not in the worker's servable list, and this file is an intermediate the publisher reads, not a
# file the app serves. Nothing outside refresh_channels.py needs it.
FETCH_STATE = os.path.join(ROOT, 'pipeline', 'channel_listing_state.json')
FETCH_LOG = os.path.join(ROOT, 'pipeline', 'channel_listing_fetch_log.json')
REGISTRY = os.path.join(ROOT, 'channels_frequencies.json')

SOURCE_URL = 'https://live-feed.net/tv-guide'
SOURCE_NAME = 'live-feed.net/tv-guide'
UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36'

# The page renders every kickoff in its own zone, not UTC and not Cairo. Measured 2026-12-07 against
# the published kickoff_utc of the same fixtures: Venezia-Sassuolo 20:30 on the page is 17:30Z, and
# Fiorentina-Cagliari 22:45 is 19:45Z. Sweeping the whole day at +2/+3/+4 found 4/11/0 kickoff hits
# and 0/8/0 name agreements, so +3 is the page's zone and every other offset is wrong.
# Cairo (the owner's clock, and the zone the channels lane reports in) is UTC+2, so the page reads one
# hour LATER than the Arabic report for the same fixture. Everything this module stores is UTC.
SITE_UTC_OFFSET = 3
KICK_TOLERANCE_MIN = 5   # a listing row may drift a few minutes from the fixture's kickoff
NAME_MIN = 0.82          # both names must reach this, after normalisation
NAME_MARGIN = 0.05       # ... and the winner must beat the runner-up by this much, or the row is dropped
MAX_DAY_SKEW_DAYS = 1    # a row may sit on the neighbouring day (after-midnight kickoffs)

# words that say what kind of thing a channel is, never which one. Both spellings of the ta-marbuta are
# listed because channel_key() has already folded ة to ه by the time it looks a word up here.
STOP = {'قناة', 'قناه', 'قنوات', 'منصة', 'منصه', 'تطبيق', 'channel', 'channels', 'network', 'tv', 'the'}


# ---------------------------------------------------------------- fetch

def now():
    return dt.datetime.now(dt.timezone.utc)


def stamp(d=None):
    return (d or now()).strftime('%Y-%m-%dT%H:%M:%SZ')


def get(url, timeout=35):
    req = urllib.request.Request(quote_url(url), headers={'User-Agent': UA, 'Accept-Language': 'ar,en;q=0.8'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode('utf-8', 'replace')


# ---------------------------------------------------------------- parse

def _txt(v):
    return re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', v or ''))).strip()


def _full_channels(value):
    """The card's full channel block, unescaped from `data-full-channels`.

    The attribute holds HTML with its quotes backslash-escaped, itself HTML-escaped: a row arrives as
    `&quot;&lt;div class=\\"sch-ch-row\\"&gt;`. Both layers come off, in that order, or nothing parses.
    """
    if not value:
        return ''
    out = html.unescape(value).replace('\\"', '"')
    # the page also writes the Arabic as \uXXXX escapes inside the attribute, so a commentator arrives as
    # `\ud83c\udfa4 \u0641\u064a\u0635\u0644` - the emoji and the name as escape codes, not as text.
    out = re.sub(r'\\u([0-9a-fA-F]{4})', lambda m: chr(int(m.group(1), 16)), out)
    # an emoji arrives as a surrogate pair, so the two halves are joined back into one character or the
    # commentator line keeps `\ud83c\udfa4` where the microphone was and the strip below never matches it
    try:
        out = out.encode('utf-16', 'surrogatepass').decode('utf-16')
    except (UnicodeEncodeError, UnicodeDecodeError):
        pass
    return out


def parse(page, page_url=SOURCE_URL, read_at=None):
    """[row] for every match card on the guide page.

    One <article class="sch-match"> per match. The card carries its own server-rendered date and time
    in data-server-date / data-server-time and both team names in data-i18n-en / data-i18n-ar.

    The channels are read from `data-full-channels`, not from the visible block. Owner 2026-12-12
    (parent): the visible `.sch-ch-row` is one row per card, and the full list is the same markup
    HTML-escaped into an attribute, with its quotes backslash-escaped - so a plain grep for
    `class="sch-ch-row"` finds 33 elements and misses the 543 rows inside the attributes. Measured on the
    page that day: 33 attributes, 543 channel rows, 240 distinct names. Reading the visible block only is
    why a card that lists 32 broadcasters reached the file as one.

    The attribute is still stripped from the body before the team names are read: it is an escaped copy of
    the card, and reading it twice is how a team name ends up parsed out of a channel row.
    """
    out = []
    for chunk in re.split(r'(?=<article class="sch-match)', page)[1:]:
        art = chunk.split('</article>')[0]
        attrs = dict(re.findall(
            r'data-(league-title|league-title-ar|league-icon|server-date|server-time|server-next-day)="([^"]*)"',
            art))
        full = re.search(r'data-full-channels="([^"]*)"', art, re.S)
        body = re.sub(r'data-full-channels="[^"]*"', '', art, flags=re.S)
        teams = re.findall(
            r'<span class="sch-i18n-name" data-i18n-en="([^"]*)" data-i18n-ar="([^"]*)"', body)
        if len(teams) < 2:
            continue
        channels = []
        source = _full_channels(full.group(1)) if full else ''
        for rowm in re.split(r'<div class="sch-ch-row"', source or body)[1:]:
            nm = re.search(r'<div class="sch-ch-name"><strong>(.*?)</strong>', rowm, re.S)
            if not nm:
                continue
            cm = re.search(r'<div class="sch-ch-commentator">(.*?)</div>', rowm, re.S)
            country = re.search(r'sch-row-icon-country"><img[^>]*title="([^"]*)"', rowm)
            channels.append({
                'name': _txt(nm.group(1)),
                'commentator': re.sub(r'^\W*🎤\s*', '', _txt(cm.group(1))) or None if cm else None,
                'country': html.unescape(country.group(1)) if country else None,
                'transponders': [_txt(x) for x in re.findall(r'<span class="sch-ch-tp">(.*?)</span>', rowm, re.S)],
            })
        out.append({
            'league_en': html.unescape(attrs.get('league-title', '')),
            'league_ar': html.unescape(attrs.get('league-title-ar', '')),
            'sport': 'football' if '/football/' in attrs.get('league-icon', '') else 'other',
            'server_date': attrs.get('server-date'),
            'server_time': attrs.get('server-time'),
            'next_day': attrs.get('server-next-day'),
            'home_en': html.unescape(teams[0][0]), 'home_ar': html.unescape(teams[0][1]),
            'away_en': html.unescape(teams[1][0]), 'away_ar': html.unescape(teams[1][1]),
            'channels': channels,
            'page_url': page_url,
            'read_at': read_at or stamp(),
        })
    return out


def page_meta(page):
    """(page day, the server's own clock) as the guide states them, both in the site's zone."""
    d = re.search(r'data-server-date-value="([^"]+)"', page)
    n = re.search(r'data-server-now="([^"]+)"', page)
    return {'page_date': d.group(1) if d else None, 'server_now': n.group(1) if n else None}


def row_kickoff(row, site_offset=SITE_UTC_OFFSET):
    """UTC kickoff of a listing row, or None when the card has no date/time."""
    try:
        d = dt.datetime.strptime('%s %s' % (row['server_date'], row['server_time']), '%Y-%m-%d %H:%M')
    except (KeyError, TypeError, ValueError):
        return None
    if str(row.get('next_day') or '0') == '1':
        d += dt.timedelta(days=1)
    return (d - dt.timedelta(hours=site_offset)).replace(tzinfo=dt.timezone.utc)


# ---------------------------------------------------------------- identity

def norm(s):
    return ar.fold(s, letters=ar.LETTERS_WIDE,
                   strip_after=r'\b(سبور|الرياضي|نادي|فريق|كلوب|sc|fc)\b')


def name_score(names, target):
    """Best similarity between any of `names` and `target`, 0.0 when either side is empty."""
    nt = norm(target)
    if not nt:
        return 0.0
    best = 0.0
    for n in names:
        nn = norm(n)
        if not nn:
            continue
        best = max(best, difflib.SequenceMatcher(None, nn, nt).ratio())
    return best


def fixture_names(row, side):
    """Every spelling the published row offers for one side."""
    return [row.get('%s_name_ar' % side), row.get(side)] + list(row.get('%s_aliases' % side) or [])


def kickoff_of(row):
    try:
        return dt.datetime.strptime(row['kickoff_utc'], '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=dt.timezone.utc)
    except (KeyError, TypeError, ValueError):
        return None


_INDEX = None


def _competition_index():
    """The competition registry, read once per process: map_row runs per listing row, the map is a file."""
    global _INDEX
    if _INDEX is None:
        _INDEX = fixture_match.competition_index()
    return _INDEX


def _drop_reason(decision, k):
    """The dropped-row reason for a refusal, in the words this module's log has always used."""
    state = (decision or {}).get('state')
    stamp = k.strftime('%Y-%m-%dT%H:%MZ')
    if state == fixture_match.TIE_UNRESOLVED:
        return 'ambiguous at kickoff %s: %s' % (stamp, (decision or {}).get('reason')
                                                or 'two fixtures match equally well')
    if state == 'competition_refused':
        return 'competition disagrees at kickoff %s: %s' % (stamp, (decision or {}).get('reason')
                                                            or 'the row names another competition')
    return ('both team names did not match at kickoff %s (best %.2f, need %.2f)'
            % (stamp, (decision or {}).get('score') or 0.0, fixture_match.NAME_MIN))


def map_row(row, matches, kick=None, tolerance=KICK_TOLERANCE_MIN, index=None):
    """(match, score, reason) for one listing row - the identity is `fixture_match.pick`'s decision, nothing else.

    The kickoff stays the gate it has always been: the fixtures offered to the matcher are only those whose
    kickoff_utc sits within `tolerance` minutes of this row's, so the widened-day rule can never fire here and a
    row is never attached to a fixture at another time. Inside that window the owner's rules decide, including
    the competition: two fixtures at one minute whose names are equally close are separated by the row's own
    competition label, and a label that puts the candidate in another competition is a refusal (owner
    2026-12-09: the 0.05 margin is not evidence, the competition is). A row that carries no label is not a
    disagreement - it says so on the decision instead of dropping the row.
    """
    k = kick or row_kickoff(row)
    if k is None:
        return None, 0.0, 'no date/time on the listing row'
    window = dt.timedelta(minutes=tolerance)
    near = []
    for m in matches:
        mk = kickoff_of(m)
        if mk is None or abs(mk - k) > window:
            continue
        near.append(fixture_match.as_game(m))
    if not near:
        return None, 0.0, 'no fixture at kickoff %s (+/-%d min)' % (k.strftime('%Y-%m-%dT%H:%MZ'), tolerance)
    registry = _competition_index() if index is None else index
    stamp = k.strftime('%Y-%m-%dT%H:%M:%SZ')
    best = None
    for home, away in ((row.get('home_ar'), row.get('away_ar')), (row.get('home_en'), row.get('away_en'))):
        if not home or not away:
            continue
        asked = {'home_ar': home, 'away_ar': away, 'competition_ar': row.get('league_ar'), 'kickoff_utc': stamp}
        game, decision = fixture_match.pick(asked, near, registry)
        if game is not None:
            return game.get('published_row'), decision.get('score') or 0.0, None
        if best is None or (decision.get('score') or 0.0) > (best.get('score') or 0.0):
            best = decision
    return None, (best or {}).get('score') or 0.0, _drop_reason(best, k)


# ---------------------------------------------------------------- channel identity

_CHAN_FOLD = (
    (r'\b(be ?in|bein)\b|بي إن|بي ان|بى إن|بيأن', 'bein'),
    (r'\b(sport|sports)\b|سبورت|سبور', 'sport'),
    (r'\b(hd|إتش دي)\b', 'hd'),
    (r'thmanyah|ثمانية|ثمانيه', 'thmanyah'),
    (r'shasha|شاشا', 'shasha'),
    (r'shahid|شاهد', 'shahid'),
    (r'shoof|شوف', 'shoof'),
    (r'starz ?play|ستارزبلاي', 'starzplay'),
    (r'stc ?tv', 'stc'),
    (r'dubai sports|دبي الرياضية|دبي الرياضيه', 'dubai'),
    (r'alkass|الكأس|الكاس', 'alkass'),
    (r'ssc', 'ssc'),
    (r'\bmbc\b', 'mbc'),
    (r'on ?sport|أون سبورت|اون سبورت', 'onsport'),
    (r'time sport', 'timesport'),
    (r'watch ?it|watchit', 'watchit'),
    (r'tod ?tv', 'tod'),
)


def channel_key(name):
    """Identity of a channel name, so 'Bein Sport 2' and «بي إن سبورت 2» are the same channel.

    Digits survive: 'beIN 1' and 'beIN 2' are different channels and must never fold together. The
    brand folds, the number does not.

    Owner 2026-12-12 (parent): the page writes the platform into the name - «MBC Shahid منصة شاهد»,
    «Shasha منصة شاشا» - and the registry keeps the platform in its own field, so the two spellings of one
    channel folded to two keys and the apply recorded five conflicts against a channel match_channels.json
    had already published. The trailing platform segment comes off before the fold, through the same
    function the registry index uses, so every reader strips the same thing.
    """
    name = _nk.without_platform_suffix(name)
    t = unicodedata.normalize('NFKC', name or '').lower()
    t = re.sub(r'[\u064b-\u0652\u0640]', '', t)
    t = t.translate(str.maketrans('أإآىةؤئ٠١٢٣٤٥٦٧٨٩', 'ااايهوي0123456789'))
    for pat, rep in _CHAN_FOLD:
        t = re.sub(pat, rep, t)
    words = [w for w in re.split(r'[^a-z0-9\u0621-\u064a]+', t) if w and w not in STOP]
    # 'sport' says nothing about which channel: «بي إن سبورت 2» and 'Bein Sport 2' have to fold to the
    # same key, and 'Dubai Sports دبي الرياضية ١' carries the brand twice, once in each script. The
    # number always survives, so beIN 1 and beIN 2 stay two channels.
    words = [w for w in words if w != 'sport']
    seen, out = set(), []
    for w in words:
        if w not in seen:
            seen.add(w)
            out.append(w)
    return ' '.join(out)


# A bare platform label names a platform, not a channel: «ثمانية» alone could be the app or any of the numbered
# channels, so it resolves to no id and the row says why. Same rule as channel_merge.PLATFORM_ONLY, whose fold is a
# different function, so the labels are named here too (2026-12-07).
PLATFORM_LABELS = ('ثمانية', 'thmanyah')
PLATFORM_LABEL_STATE = ('«ثمانية» alone names more than one channel (the app and the numbered channels), '
                        'so no single id is claimed')
NO_MATCH_STATE = 'no exact registry match for this channel name'


def registry_index():
    """folded registry name -> channel_id, from the registry and nothing else.

    2026-12-07: this replaces writing channel_key(name) into channel_id. channel_key is the
    identity used to compare two names and it drops the word sport on purpose, so as an id it invented
    `sharjah 2` for «Sharjah Sports 2» - a value that is not a registry key and named nothing. An id comes from
    the registry or it is null; a name that folds to two different registry channels is ambiguous and stays
    null rather than picking one.
    """
    idx, clash = {}, set()
    try:
        rows = json.load(open(REGISTRY, encoding='utf-8')).get('channels') or []
    except Exception:  # noqa: BLE001 - no registry, no id: a row keeps a null id rather than a guess
        return {}
    for c in rows:
        cid = c.get('channel_id')
        if not cid:
            continue
        for s in [cid, c.get('channel_ar'), c.get('ledger_name')] + list(c.get('aliases_ar') or []):
            k = channel_key(s)
            if not k or k in {channel_key(x) for x in PLATFORM_LABELS}:
                continue
            if idx.get(k, cid) != cid:
                clash.add(k)
            else:
                idx.setdefault(k, cid)
    for k in clash:
        idx.pop(k, None)
    return idx


def _exact_key(name):
    return ar .fold (name ,letters =ar .LETTERS_WIDE ,digits ='arabic',keep ='all')


def exact_index():
    """exactly-spelled registry name -> channel_id. A name two rows claim is dropped rather than guessed."""
    idx, clash = {}, set()
    try:
        rows = json.load(open(REGISTRY, encoding='utf-8')).get('channels') or []
    except Exception:  # noqa: BLE001 - no registry, no id
        return {}
    for c in rows:
        cid = c.get('channel_id')
        if not cid:
            continue
        for s in [c.get('channel_ar'), c.get('ledger_name')] + list(c.get('aliases_ar') or []):
            k = _exact_key(s)
            if not k:
                continue
            if idx.get(k, cid) != cid:
                clash.add(k)
            else:
                idx.setdefault(k, cid)
    for k in clash:
        idx.pop(k, None)
    return idx


def resolve_channel(name, index=None):
    """(channel_id, state) for a channel name: a registry id, or None with the reason it is None.

    The order is exact spelling first, then the lossy fold, and a bare platform label never resolves.
    """
    exact = exact_index().get(_exact_key(name))
    if exact:
        return exact, None
    k = channel_key(name)
    if not k:
        return None, NO_MATCH_STATE
    if k in {channel_key(x) for x in PLATFORM_LABELS}:
        return None, PLATFORM_LABEL_STATE
    cid = (registry_index() if index is None else index).get(k)
    return (cid, None) if cid else (None, NO_MATCH_STATE)


def channel_ar(name):
    """The Arabic segment of a page channel name ('Thmanyah منصة ثمانية' -> 'منصة ثمانية'), else None."""
    # 2026-12-13 (parent 18:56Z): the segment was Arabic letters and spaces only, so the channel NUMBER was dropped -
    # «ثمانية 2» came out «ثمانية», the network name, and the centre served it as the channel on 7 rows. A name that
    # loses its number stops being a channel and becomes the family it belongs to, which is a different fact for a
    # different field. The segment still has to START with an Arabic letter (so a Latin name yields nothing, as
    # before), but it now keeps the digits that follow: «ثمانية 2» stays «ثمانية 2», and «BEIN SPORTS 1» still yields
    # no Arabic segment rather than the bare number.
    parts = re.findall(r'[\u0621-\u064a][\u0621-\u064a0-9\u0660-\u0669\s]*', name or '')
    s = ' '.join(p.strip() for p in parts).strip()
    return s or None


# ---------------------------------------------------------------- layer

def load(path, default):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def write(path, obj):
    tmp = path + '.tmp'
    os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


COVERAGE_HOURS = 24


def coverage_block(rows, matches, layer_rows, hours=COVERAGE_HOURS):
    """For the no-channel fixtures inside the next `hours`, did the page carry them at all?

    `dropped` records cards that failed to map. A fixture the page never carries appears nowhere, and the two
    are different facts: one is a join worth chasing, the other is a source that does not list that competition
    and never will. This block answers the second direction, one entry per upcoming no-channel fixture.
    """
    nowd = now()
    horizon = nowd + dt.timedelta(hours=hours)
    mapped = {r.get('match_key') for r in layer_rows}
    football = [r for r in rows if r.get('sport') == 'football']
    out = []
    for m in matches:
        if m.get('channel'):
            continue
        k = kickoff_of(m)
        if k is None or k < nowd - dt.timedelta(hours=3) or k > horizon:
            continue
        key = m.get('match_key')
        status, score = 'absent', 0.0
        if key in mapped:
            status = 'mapped'
        else:
            for r in football:
                h = max([name_score(fixture_names(m, 'home'), r.get(x))
                         for x in ('home_ar', 'home_en') if r.get(x)] or [0.0])
                a = max([name_score(fixture_names(m, 'away'), r.get(x))
                         for x in ('away_ar', 'away_en') if r.get(x)] or [0.0])
                score = max(score, min(h, a))
            if score >= NAME_MIN:
                status = 'dropped'   # the page carries this match and our join refused the card
        out.append({'match_key': key, 'kickoff_utc': m.get('kickoff_utc'),
                    'home': m.get('home_name_ar') or m.get('home'),
                    'away': m.get('away_name_ar') or m.get('away'),
                    'competition': m.get('competition'), 'page_status': status,
                    'name_score': round(score, 2) if status == 'dropped' else None})
    out.sort(key=lambda x: (x.get('kickoff_utc') or '', x.get('match_key') or ''))
    counts = {}
    for x in out:
        counts[x['page_status']] = counts.get(x['page_status'], 0) + 1
    return {'hours': hours, 'targets': len(out), 'counts': counts,
            'note': ('One entry per fixture with no channel in the next %d hours. mapped: the page carried it and '
                     'the join took it. dropped: the page carries this match and the join refused the card, so it '
                     'is a join to chase. absent: the page does not mention it at all, so this source will never '
                     'fill it - absent is not dropped, and a competition the page never carries leaves no trace '
                     'in dropped[]' % hours),
            'rows': out}


# A row the page carries and the centre has no fixture for is a READ, not a refusal. Owner 2026-12-10 (parent):
# «ماتش المركز لسه مافيهوش بقى مش قادر يشيل سطر قناة، حتى لو لاير القنوات قراه» - the read has to be stored, and
# the centre filter belongs to publish time. A row that shares the kickoff and names other teams stays a refusal.
def carried_by_the_centre(row, matches):
    """Does the centre carry this fixture at ANY kickoff? Names only, both sides, the same NAME_MIN the join uses.

    The sentence the join gives is never consulted: a kickoff with no fixture beside it and a kickoff whose fixture
    names other teams produce the same sentence, and only the names say whether the match is ours.

    The question this answers is not «does the join accept this row» but «is this match ours at all». A row whose two
    names appear nowhere in the centre is a match we do not carry yet: the read is kept and the centre filter runs
    at publish time. A row whose names DO appear, at another kickoff or under another competition, is a disagreement
    about the time and stays a refusal.
    """
    # a stored row keeps the names as the card prints them (`home`/`away`), a fresh one has both spellings
    mine = ((row.get('home_ar'), row.get('away_ar')), (row.get('home_en'), row.get('away_en')),
            (row.get('home'), row.get('away')))
    for m in matches or []:
        home = m.get('home_name_ar') or m.get('home') or ''
        away = m.get('away_name_ar') or m.get('away') or ''
        if not home or not away:
            continue
        for mine_home, mine_away in mine:
            if not mine_home or not mine_away:
                continue
            ok_home, _ = fixture_match.side_ok(mine_home, home, fixture_match.NAME_MIN)
            ok_away, _ = fixture_match.side_ok(mine_away, away, fixture_match.NAME_MIN)
            if ok_home and ok_away:
                return True
    return False


def scope_key(rec):
    """What makes two cycles' rows the same read: the two clubs and the kickoff."""
    return ('%s|%s|%s' % (str(rec.get('home') or '').strip().lower(),
                          str(rec.get('away') or '').strip().lower(),
                          str(rec.get('kickoff_utc') or '')[:16]))


def carry_scope(out_of_scope, previous, matches, at):
    """(rows, stats): this cycle's stored reads, carried forward, with the ones that came into scope marked.

    A read kept today is only worth keeping if somebody can see it arrive. Every stored row carries the cycle it
    was first seen (`first_seen_at`) and how many cycles it has been waiting (`cycles`); a row from `previous`
    whose match is now in the centre is marked `entered_scope` with the cycle it arrived (`entered_scope_at`), and
    counted in `entered_scope`. Without those two numbers the inversion is a promise, not a measurement.
    """
    stats = {'out_of_scope': len(out_of_scope), 'out_of_scope_new': 0, 'entered_scope': 0}
    before = {}
    for rec in previous or []:
        if isinstance(rec, dict) and rec.get('state') == 'out_of_scope':
            before[scope_key(rec)] = rec
    now_keys = set()
    for rec in out_of_scope:
        k = scope_key(rec)
        now_keys.add(k)
        old = before.get(k)
        rec['first_seen_at'] = (old or {}).get('first_seen_at') or rec.get('read_at') or at
        rec['cycles'] = int((old or {}).get('cycles') or 0) + 1
        if not old:
            stats['out_of_scope_new'] += 1
    arrived = []
    for k, old in before.items():
        if k in now_keys:
            continue
        if carried_by_the_centre(old, matches):
            kept = dict(old)
            kept['state'] = 'entered_scope'
            kept['entered_scope_at'] = at
            arrived.append(kept)
            stats['entered_scope'] += 1
        else:
            kept = dict(old)
            kept['cycles'] = int(kept.get('cycles') or 0) + 1
            out_of_scope.append(kept)
    stats['out_of_scope'] = len(out_of_scope)
    stats['waiting'] = len([r for r in out_of_scope if r.get('state') == 'out_of_scope'])
    out_of_scope.sort(key=lambda r: (r.get('kickoff_utc') or '', scope_key(r)))
    return out_of_scope + arrived, stats


def carry_the_rows_the_page_went_quiet_about(layer_rows, matches, previous_rows, at):
    """A published row the page did not name this cycle is carried, and says so.

    Owner 2026-12-19 (parent 06:25/06:29 EET): 2026-12-19|19:00|ys:149599|ys:102199 was published in
    pipeline/channel_listing_layer.json and the next cycle did not name it, so the layer dropped it and the content
    guard refused the push (base_rows 23 -> local_rows 22, `undeclared match_key`). Every run of match-channels-file
    was refused on that one row and match_channels.json stood at 02:22:15Z for 2.5 hours.

    The decision: carry it, with the carry written on the row. The centre is the judge of whether a match exists;
    the page is only a source for its channel. So a row is carried only while its match is still in the centre, and
    it carries `carried_from_previous_publish` (the read it was published on) and `source_silent_since` (the last
    time the page named it). A row whose match has left the centre is not carried - that is a real removal.
    """
    have = {r.get('match_key') for r in layer_rows}
    centre_keys = {m.get('match_key') for m in (matches or [])}
    carried = []
    for old_row in (previous_rows or []):
        key = old_row.get('match_key')
        if not key or key in have or key not in centre_keys:
            continue
        rec = dict(old_row)
        rec['carried_from_previous_publish'] = old_row.get('carried_from_previous_publish') or old_row.get('read_at')
        rec['source_silent_since'] = old_row.get('source_silent_since') or old_row.get('read_at')
        rec['carried_at'] = at
        carried.append(rec)
    return carried


def build_layer(rows, matches, site_offset=SITE_UTC_OFFSET, tolerance=KICK_TOLERANCE_MIN, previous=None,
                at=None, previous_rows=None):
    """{layer, stats}: one layer row per confidently mapped match, one out_of_scope row per read the centre has
    no fixture for, one dropped entry per row the join refused.

    `previous` is the out_of_scope list the last cycle wrote. It is how a stored read becomes a measured one: a row
    seen before keeps its first sighting and its cycle count, and the cycle its match turns up in the centre is the
    cycle it is marked `entered_scope` - the number that says the inversion is working, instead of a promise that
    it will."""
    layer_rows, dropped, out_of_scope = [], [], []
    # The competition gate runs only when the registry is supplied, and map_row always supplies it: counting every
    # evaluation is what says whether the gate is asleep or working (2026-12-09). A published zero is a fact.
    fixture_match.reset_gate_stats()
    football = [r for r in rows if r.get('sport') == 'football']
    for r in football:
        kick = row_kickoff(r, site_offset)
        m, score, reason = map_row(r, matches, kick=kick, tolerance=tolerance)
        if m is None:
            kept = {'home': r.get('home_en') or r.get('home_ar'), 'away': r.get('away_en') or r.get('away_ar'),
                    # both spellings, because the cycle that asks whether the match has arrived asks the centre
                    # in the names the centre writes, and the card's name is the English one
                    'home_ar': r.get('home_ar'), 'away_ar': r.get('away_ar'),
                    'home_en': r.get('home_en'), 'away_en': r.get('away_en'),
                    'league': r.get('league_en'), 'server_date': r.get('server_date'),
                    'server_time': r.get('server_time'),
                    'kickoff_utc': kick.strftime('%Y-%m-%dT%H:%M:%SZ') if kick else None,
                    'channels': r.get('channels') or [],
                    'page_url': r.get('page_url'), 'read_at': r.get('read_at'),
                    'reason': reason}
            if not carried_by_the_centre(r, matches):
                # the page named this fixture and we do not carry it yet. The read is kept whole so the day it
                # enters the centre its channel is already here - the filter that hides it runs at publish time.
                kept['state'] = 'out_of_scope'
                out_of_scope.append(kept)
            else:
                kept['state'] = 'refused'
                dropped.append(kept)
            continue
        first = r['channels'][0] if r['channels'] else {}
        rec = {
            'match_key': m.get('match_key'),
            'kickoff_utc': m.get('kickoff_utc'),
            'home': m.get('home_name_ar') or m.get('home'),
            'away': m.get('away_name_ar') or m.get('away'),
            'competition': m.get('competition'),
            'channel': first.get('name') or None,
            'channel_ar': channel_ar(first.get('name')) if first.get('name') else None,
            'commentator': first.get('commentator') or None,
            'channels': r['channels'],
            'match_score': round(score, 2),
            'page_url': r['page_url'],
            'read_at': r['read_at'],
            'source': SOURCE_NAME,
            'channel_state': 'announced' if first.get('name') else 'not_yet',
            'was_state': m.get('channel_state'),
        }
        layer_rows.append(rec)
    _at = at or stamp()
    carried_rows = carry_the_rows_the_page_went_quiet_about(layer_rows, matches, previous_rows, _at)
    if carried_rows:
        layer_rows.extend(carried_rows)
        print('carried from the previous publish: %d row(s) the page did not name this cycle, still in the centre '
              '(%s)' % (len(carried_rows), ', '.join(r.get('match_key') or '?' for r in carried_rows)))
    layer_rows.sort(key=lambda x: (x.get('kickoff_utc') or '', x.get('match_key') or ''))
    out_of_scope, scope_stats = carry_scope(out_of_scope, previous, matches, _at)
    stats = {'page_rows': len(rows), 'football_rows': len(football),
             'rows_with_channel': sum(1 for r in football if r['channels']),
             'mapped': len(layer_rows),
             'carried_from_previous_publish': len(carried_rows),
             'mapped_with_channel': sum(1 for r in layer_rows if r.get('channel')),
             'dropped': len(dropped),
             'out_of_scope': len(out_of_scope),
             'competition_gate': fixture_match.gate_stats()}
    stats.update(scope_stats)
    layer = {'schema': 1, 'source': SOURCE_NAME, 'url': SOURCE_URL,
             'site_utc_offset': site_offset, 'kick_tolerance_min': tolerance,
             'read_at': rows[0]['read_at'] if rows else None,
             'note': ('Per-match channel/commentator rows from the live-feed.net TV guide. A row maps only on '
                      'date + both names + kickoff (UTC, +/-%d min); anything else is in `dropped` with its '
                      'reason. Applied into match_channels.json by channel_listing_layer.py --apply, called '
                      'from refresh_channels.py; goal.com/ar keeps the value when the two disagree.' % tolerance),
             'counts': stats, 'matches': layer_rows, 'dropped': dropped,
             'out_of_scope': [r for r in out_of_scope if r.get('state') == 'out_of_scope'],
             'entered_scope': [r for r in out_of_scope if r.get('state') == 'entered_scope'],
             'page_coverage': coverage_block(rows, matches, layer_rows)}
    return layer, stats


def rows_from_the_card(page, page_url=SOURCE_URL, read_at=None):
    """The guide's cards as this layer's rows, read by the reader that owns the card.

    Parent 2026-12-18 03:38 Cairo: the guide stopped being server-rendered. The card is now a JSON string inside a
    `<script>` element (escaped `\\u003c` and `\\"`), and a card that carries its channel rows is
    `class="sch-match sch-match-warm"`, so this module's own `parse` found no `<article class="sch-match">` at all
    and the lane failed with "no match cards parsed" on a page that carried 18. `scripts/read_livefeed_card.py`
    already decodes the payload and resolves the masked channel names through `livefeed_names.json`; this function
    maps its output onto the row shape `build_layer` reads, so the page has one parser and not two.
    """
    import read_livefeed_card as card_reader
    card, parse_state = card_reader.card_html(page)
    matches = card_reader.parse(card)
    names = card_reader.load_names()
    bodies = card_reader._ART.findall(card)
    rows = []
    for i, m in enumerate(matches):
        channels = m.get('channels') or []
        card_reader.resolve_names(channels, names)
        icon = ''
        if i < len(bodies):
            icon = dict(card_reader._ATTR.findall(bodies[i])).get('league-icon') or ''
        rows.append({
            'league_en': m.get('competition'),
            'league_ar': m.get('competition_ar'),
            'sport': 'football' if (not icon or '/football/' in icon) else 'other',
            'server_date': m.get('server_date'),
            'server_time': m.get('server_time'),
            'next_day': m.get('server_next_day'),
            'home_en': m.get('home'), 'home_ar': m.get('home_ar'),
            'away_en': m.get('away'), 'away_ar': m.get('away_ar'),
            'channels': [{'name': c.get('channel'), 'commentator': c.get('commentator'), 'country': None,
                          'transponders': [c.get('tp')] if c.get('tp') else [],
                          'token': c.get('token'), 'channel_name_unresolved': bool(c.get('channel_name_unresolved'))}
                         for c in channels],
            'page_url': page_url, 'read_at': read_at, 'parse_state': parse_state,
        })
    return rows, parse_state


def fetch(args=None):
    """One GET of the guide, then write the layer. `--page` replays a saved page instead (no network)."""
    args = args or {}
    pub = load(CHANNELS, None)
    if not pub or 'matches' not in pub:
        sys.exit('match_channels.json not found next to this script')
    page_path = args.get('--page')
    if page_path:
        with open(page_path, encoding='utf-8', errors='replace') as f:
            page = f.read()
        page_url = args.get('--page-url') or 'file://' + os.path.abspath(page_path)
        read_at = args.get('--read-at') or stamp()
    else:
        t0 = now()
        page = get(SOURCE_URL)
        page_url = SOURCE_URL
        read_at = stamp(t0)
    rows, parse_state = rows_from_the_card(page, page_url=page_url, read_at=read_at)
    carriers = sum(1 for r in rows for c in (r.get('channels') or []) if c.get('transponders'))
    if not rows or not carriers:
        # Parent 2026-12-18 03:38 Cairo: an empty read is a failure, not a quiet cycle. The old line printed
        # "layer unchanged" and returned 2 on a page that had 18 cards, and the sentence read like a calm no-op.
        print('no match cards parsed from %s (parse_state %s, rows %d, carriers %d) - layer unchanged, and an '
              'empty read is a failure not a quiet cycle' % (page_url, parse_state, len(rows), carriers))
        return 2
    _prev = (load(LAYER, {}) or {})
    layer, stats = build_layer(rows, pub['matches'],
                               site_offset=int(args.get('--site-offset', SITE_UTC_OFFSET)),
                               tolerance=int(args.get('--tolerance', KICK_TOLERANCE_MIN)),
                               previous=(_prev.get('out_of_scope') or []) + (_prev.get('entered_scope') or []),
                               previous_rows=_prev.get('matches') or [])
    layer.update(page_meta(page))
    layer['updated'] = stamp()
    if '--dry-run' in args:
        print(json.dumps(stats, ensure_ascii=False))
        for r in layer['matches'][:40]:
            print('  %-34s %-26s %s' % ((r['home'] + ' - ' + r['away'])[:34], (r['channel'] or '-')[:26], r['commentator'] or ''))
        return 0
    write(LAYER, layer)
    # 2026-12-12: this function wrote the layer and nothing else, so the fetch log and the state stayed on
    # 2026-12-11T00:41:32Z while the layer was being read every round. The log said the lane was dead while it
    # was alive - the guard lied in the safe direction, and nobody went looking. The round is logged in the same
    # call that writes the layer, so the two can never disagree again.
    entry = {'at': read_at, 'pages': 0 if page_path else 1, 'rows': stats['mapped'],
             'with_channel': stats['mapped_with_channel'], 'dropped': stats['dropped'], 'first_error': None}
    _log = load(FETCH_LOG, {'schema': 1, 'rounds': []})
    _log['rounds'] = ((_log.get('rounds') or []) + [entry])[-400:]
    _log['updated'] = entry['at']
    write(FETCH_LOG, _log)
    _st = load(FETCH_STATE, {'schema': 1})
    _st['schema'] = 1
    _st['last_round_at'] = entry['at']
    write(FETCH_STATE, _st)
    print('layer written: %d rows (%d with a channel, %d dropped) from %d football rows; round %s logged'
          % (stats['mapped'], stats['mapped_with_channel'], stats['dropped'], stats['football_rows'], entry['at']))
    for d in layer['dropped']:
        print('  dropped %s - %s: %s' % (d['home'], d['away'], d['reason']))
    return 0


def maybe_fetch_in_cycle(max_pages=1, gap_min=30):
    """Fetch a round from inside the publisher's cycle, bounded and logged.

    One GET is enough for a whole day, so `max_pages` exists only to keep the signature the sibling
    layer has; a round never issues more than one request. The gap keeps the cycle from hitting the
    site every few minutes, and every round writes a line to pipeline/channel_listing_fetch_log.json -
    a lane that stops has to say so.
    """
    if RETIRED:
        print('channel listing lane retired: no fetch, no round logged')
        return 0
    state = load(FETCH_STATE, {'schema': 1})
    try:
        age_min = (now() - dt.datetime.strptime(state.get('last_round_at') or '',
                                                '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=dt.timezone.utc)
                   ).total_seconds() / 60
    except (TypeError, ValueError):
        age_min = 1e9
    if age_min < gap_min:
        print('channel listing round skipped: last round %.0f min ago (gap %d min)' % (age_min, gap_min))
        return 0
    entry = {'at': stamp(), 'pages': 0, 'rows': 0, 'with_channel': 0, 'dropped': 0, 'first_error': None}
    try:
        pub = load(CHANNELS, None) or {'matches': []}
        page = get(SOURCE_URL)
        entry['pages'] = 1
        rows = parse(page)
        if not rows:
            # a page that parsed to nothing is a page whose markup moved, not a day without football: keep
            # the last good layer rather than replacing it with an empty one
            raise ValueError('no match cards parsed from %s' % SOURCE_URL)
        _prev = (load(LAYER, {}) or {})
        layer, stats = build_layer(rows, pub['matches'],
                                   previous=(_prev.get('out_of_scope') or []) + (_prev.get('entered_scope') or []),
                               previous_rows=_prev.get('matches') or [])
        layer.update(page_meta(page))
        layer['updated'] = stamp()
        write(LAYER, layer)
        entry.update({'rows': stats['mapped'], 'with_channel': stats['mapped_with_channel'],
                      'dropped': stats['dropped']})
    except Exception as e:  # noqa: BLE001 - a fetch problem must not stop the publish
        entry['first_error'] = '%s: %s' % (type(e).__name__, e)
    log = load(FETCH_LOG, {'schema': 1, 'rounds': []})
    log['rounds'] = (log.get('rounds') or []) + [entry]
    log['rounds'] = log['rounds'][-400:]
    log['updated'] = entry['at']
    write(FETCH_LOG, log)
    state['schema'] = 1
    state['last_round_at'] = entry['at']
    write(FETCH_STATE, state)
    print('channel listing round %s: pages=%d rows=%d with_channel=%d dropped=%d first_error=%s'
          % (entry['at'], entry['pages'], entry['rows'], entry['with_channel'], entry['dropped'], entry['first_error']))
    return 0


# ---------------------------------------------------------------- merge

def incumbent_of(row):
    """(channel, source_label) the published row already carries, goal.com/ar first.

    A pair tagged origin 'goal' is the daily table's value and outranks everything; otherwise the first
    named pair is the incumbent. Nothing is ever removed from `pairs`.
    """
    pairs = [p for p in (row.get('pairs') or []) if (p.get('channel') or '').strip()]
    for p in pairs:
        if 'goal' in set((p.get('origin_set') or []) + ([p.get('origin')] if p.get('origin') else [])):
            return p.get('channel'), (p.get('source_label') or 'goal.com/ar')
    if pairs:
        return pairs[0].get('channel'), (pairs[0].get('source_label') or pairs[0].get('origin') or 'published')
    return None, None


def incumbent_id(row):
    """The registry id the published row's incumbent pair carries, or None.

    Owner 2026-12-12 (parent): the two sources write one channel in two scripts - goal.com/ar published
    «إم بي سي شاهد رياضة» and the TV guide offers «MBC Shahid» - so a comparison of folded names can never
    match them, and the apply recorded five conflicts against a channel match_channels.json had already
    published. The registry is the one place that knows those two spellings are one channel, and every pair
    already carries the id it resolved to, so the ids are compared and the names are the fallback.
    """
    pairs = [p for p in (row.get('pairs') or []) if (p.get('channel') or '').strip()]
    for p in pairs:
        if 'goal' in set((p.get('origin_set') or []) + ([p.get('origin')] if p.get('origin') else [])):
            return p.get('channel_id')
    if pairs:
        return pairs[0].get('channel_id')
    return None


def registry_platforms(path=None):
    """channel_id -> the platform the registry names for it, or 'unknown' when it names none.

    Owner 2026-12-12 (parent): a pair whose platform is null cannot be placed on the card, and the build guard
    refuses a file where that count grows. "We do not know this channel's platform" is a state the row can say,
    so it says `unknown` rather than carrying a null that says nothing. Measured when this was added: of the 231
    channels the guide listed in one day, 19 were in the registry and 4 of those had a platform named.
    """
    try:
        rows = json.load(open(path or REGISTRY, encoding='utf-8')).get('channels') or []
    except Exception:  # noqa: BLE001 - no registry, no platform: the pair still carries 'unknown'
        return {}
    out = {}
    for c in rows:
        cid = c.get('channel_id')
        if cid:
            out[cid] = (c.get('platform') or 'unknown')
    return out


_PLATFORMS = {}


def _platforms():
    """The registry's platform per channel id, read once per run."""
    global _PLATFORMS
    if not _PLATFORMS:
        _PLATFORMS = registry_platforms()
    return _PLATFORMS


def _add_remaining_channels(row, rec, ids):
    """Every other broadcaster the card lists, as later pairs on the row, and how many were added.

    Owner 2026-12-12 (parent): a card lists 22 to 32 channels and this module wrote only the first, so the 513
    channel rows the layer holds reached match_channels.json as 30. A match airs on more than one channel, and
    the row's own `channel` keeps the value the app shows; the rest are pairs a detail pane can read. Nothing is
    overwritten and nothing is invented: a name the card does not carry is never added, and a channel already on
    the row - by folded name or by registry id - is skipped rather than written twice.
    """
    names = [c.get('name') for c in (rec.get('channels') or [])
             if isinstance(c, dict) and (c.get('name') or '').strip()]
    if not names:
        return 0
    pairs = row.setdefault('pairs', [])
    have = {channel_key(p.get('channel')) for p in pairs}
    have_ids = {p.get('channel_id') for p in pairs if p.get('channel_id')}
    page, at = rec.get('url'), rec.get('read_at')
    n = 0
    for nm in names:
        k = channel_key(nm)
        if not k or k in have:
            continue
        cid, cid_state = resolve_channel(nm, ids)
        if cid and cid in have_ids:
            continue
        pair = {'channel': nm, 'commentator': None,
                'sources': ['%s (read %s)' % (SOURCE_NAME, at)],
                'tags': [{'origin': 'tvguide', 'source': SOURCE_NAME}],
                'origin': 'tvguide', 'origin_set': ['tvguide'], 'source_label': SOURCE_NAME,
                'channel_id': cid, 'platform': _platforms().get(cid) or 'unknown'}
        if page:
            pair['source_url'] = page
        if at:
            pair['checked_at'] = at
        if cid is None:
            pair['channel_id_state'] = cid_state
        pairs.append(pair)
        have.add(k)
        if cid:
            have_ids.add(cid)
        n += 1
    return n


def find_row(rec, pub):
    """The published row this layer row describes: by key, then legacy key, then kickoff + both names."""
    by_key = {r.get('match_key'): r for r in pub['matches']}
    row = by_key.get(rec.get('match_key'))
    if row is not None:
        return row, 'key'
    by_legacy = {}
    for r in pub['matches']:
        for lk in r.get('legacy_keys') or []:
            by_legacy.setdefault(lk, []).append(r)
    old = by_legacy.get(rec.get('match_key')) or []
    if len(old) == 1:
        return old[0], 'legacy'
    k = rec.get('kickoff_utc')
    hits = []
    for r in pub['matches']:
        if r.get('kickoff_utc') != k:
            continue
        hs = min(name_score(fixture_names(r, 'home'), rec.get('home') or ''),
                 name_score(fixture_names(r, 'away'), rec.get('away') or ''))
        if hs >= NAME_MIN:
            hits.append((hs, r))
    if len(hits) == 1:
        return hits[0][1], 'fixture'
    return None, None


def apply_layer(args=None):
    """Merge the layer into match_channels.json. Called by refresh_channels.py inside its own write."""
    args = args or {}
    dry = '--dry-run' in args
    pub = load(CHANNELS, None)
    layer = load(LAYER, None)
    if not pub or 'matches' not in pub:
        sys.exit('match_channels.json not found')
    if not layer or not layer.get('matches'):
        print('no channel listing rows to apply')
        return 0

    filled = conflicts = agreed = missed = already = added = 0
    changed = False
    conflict_rows, filled_rows = [], []
    ids = registry_index()
    for rec in layer['matches']:
        ch = (rec.get('channel') or '').strip()
        if not ch:
            continue  # the page named no channel for this match: nothing to write, nothing to claim
        row, how = find_row(rec, pub)
        if row is None:
            missed += 1
            continue
        incumbent, inc_source = incumbent_of(row)
        cid, cid_state = resolve_channel(ch, ids)
        # 2026-12-10: the page and the moment were written into the label as prose -
        # «live-feed.net/tv-guide (read 2026-12-09T15:26:06Z)» - and a label is not a field: nothing can count it,
        # and the 16 names this lane supplied reached the card with no page. Both are fields now. The label keeps
        # its shape so nothing that reads it breaks.
        _page = rec.get('url') or layer.get('url')
        _at = rec.get('read_at') or layer.get('read_at')
        pair = {'channel': ch, 'commentator': rec.get('commentator') or None,
                'sources': ['%s (read %s)' % (SOURCE_NAME, rec.get('read_at'))], 'platform': None,
                'tags': [{'origin': 'tvguide', 'source': SOURCE_NAME}],
                'origin': 'tvguide', 'origin_set': ['tvguide'],
                'source_label': SOURCE_NAME, 'channel_id': cid,
                'platform': _platforms().get(cid) or 'unknown'}
        if _page:
            pair['source_url'] = _page
        if _at:
            pair['checked_at'] = _at
            if (rec.get('commentator') or '').strip():
                pair['commentator_read_at_utc'] = _at
        if cid is None:
            # an id comes from the registry or it is null. This used to be channel_key(ch), which folded
            # «Sharjah Sports 2» to `sharjah 2` and published a key that named nothing (2026-12-07).
            pair['channel_id_state'] = cid_state
        if incumbent:
            _inc_id = incumbent_id(row)
            if channel_key(incumbent) == channel_key(ch) or (cid and _inc_id and cid == _inc_id):
                agreed += 1
                # same channel, and the page names the commentator for it. 2026-12-07: this
                # used to fill an empty field only, so the first name a pair was given was the name it kept.
                # The page is asked again on every build and may replace its own older name; the name it
                # replaced stays visible on the pair.
                for p in row.get('pairs') or []:
                    if channel_key(p.get('channel')) != channel_key(ch) or not rec.get('commentator'):
                        continue
                    had = (p.get('commentator') or '').strip()
                    moved = commentator_lane.set_commentator(p, rec['commentator'], 'tvguide')
                    if not had or moved:
                        if SOURCE_NAME not in (p.get('sources') or []):
                            p.setdefault('sources', []).append(SOURCE_NAME)
                        origins = set(p.get('origin_set') or ([p['origin']] if p.get('origin') else []))
                        origins.add('tvguide')
                        p['origin_set'] = sorted(origins)
                        if commentator_lane.set_commentator(
                                row, rec['commentator'], 'tvguide', field='commentator_ar',
                                source_key='commentator_ar_source', previous_key='commentator_ar_previous'):
                            pass
                        changed = True
                    break
                _n = _add_remaining_channels(row, rec, ids)
                added += _n
                changed = changed or bool(_n)
                continue
            # a disagreement: the published value keeps the field the app reads, both values are recorded
            already_conflict = any(
                c.get('chosen') == incumbent and c.get('second_channel') == ch
                for c in (row.get('broadcast_conflict') or []))
            if not already_conflict:
                # Two sources naming two platforms for one match is not a contradiction: both belong on the
                # row as a list a detail pane can read. The published channel stays the one the app shows.
                plats = row.get('platforms') or []
                for name, src in ((incumbent, inc_source), (ch, SOURCE_NAME)):
                    if name and not any(channel_key(x.get('channel')) == channel_key(name) for x in plats):
                        plats.append({'channel': name, 'source': src})
                row['platforms'] = plats
                row['broadcast_conflict'] = (row.get('broadcast_conflict') or []) + [{
                    'kind': 'two platforms for one match',
                    'status': 'both kept: different platforms',
                    'kept_after': [incumbent],
                    'chosen': incumbent,
                    'source': inc_source,
                    'second_channel': ch,
                    'second_source': SOURCE_NAME,
                    'page_url': rec.get('page_url'),
                    'read_at': rec.get('read_at'),
                    'fetched_at': rec.get('read_at'),
                    'reason': ('%s names %s for this match and the published row names %s; the published value '
                               'is kept and both are recorded, nothing is overwritten' % (SOURCE_NAME, ch, incumbent)),
                }]
                conflicts += 1
                changed = True
                conflict_rows.append({'fixture': '%s - %s' % (rec.get('home'), rec.get('away')),
                                      'kickoff_utc': rec.get('kickoff_utc'), 'published': incumbent,
                                      'published_source': inc_source, 'second': ch,
                                      'commentator': rec.get('commentator')})
            # the second value stays visible on the row as a later pair, never first and never as row['channel']
            pair_keys = {channel_key(p.get('channel')) for p in (row.get('pairs') or [])}
            if channel_key(ch) not in pair_keys:
                row.setdefault('pairs', []).append(pair)
                changed = True
            _n = _add_remaining_channels(row, rec, ids)
            added += _n
            changed = changed or bool(_n)
            continue
        # no channel on the row at all: this is the case the whole module exists for
        pair_keys = {channel_key(p.get('channel')) for p in (row.get('pairs') or [])}
        if channel_key(ch) in pair_keys:
            already += 1
            _n = _add_remaining_channels(row, rec, ids)
            added += _n
            changed = changed or bool(_n)
            continue
        if rec.get('commentator'):
            pair['commentator_source'] = 'tvguide'
        row.setdefault('pairs', []).append(pair)
        row['channel'] = ch
        if rec.get('commentator'):
            commentator_lane.set_commentator(row, rec['commentator'], 'tvguide', field='commentator_ar',
                                             source_key='commentator_ar_source',
                                             previous_key='commentator_ar_previous')
        row['channel_state'] = 'announced'
        filled += 1
        changed = True
        filled_rows.append({'fixture': '%s - %s' % (rec.get('home'), rec.get('away')),
                            'kickoff_utc': rec.get('kickoff_utc'), 'competition': rec.get('competition'),
                            'channel': ch, 'commentator': rec.get('commentator'),
                            'was_state': rec.get('was_state')})
        _n = _add_remaining_channels(row, rec, ids)
        added += _n
        changed = changed or bool(_n)

    print('channel listing: %d filled, %d conflicts, %d agreed, %d already present, %d rows not in the published '
          'file, %d further channel(s) added from the cards' % (filled, conflicts, agreed, already, missed, added))
    for f in filled_rows:
        print('  FILLED  %-40s %-22s %s' % ((f['fixture'])[:40], (f['competition'] or '')[:22], f['channel']))
    for c in conflict_rows:
        print('  CONFLICT %-38s published %s (%s) vs %s' % ((c['fixture'])[:38], c['published'],
                                                            c['published_source'], c['second']))
    if dry:
        print('WOULD apply: %d filled, %d conflicts' % (filled, conflicts))
        return 0
    if not changed:
        print('channel listing already applied - no change')
        return 0
    pub['updated'] = stamp()
    from refresh_channels import channel_state_of
    for m in pub['matches']:
        m['channel_state'] = channel_state_of(m)
    write(CHANNELS, pub)
    print('applied to match_channels.json: %d filled, %d conflicts' % (filled, conflicts))
    return 0


def report(args=None):
    """What the layer would add, measured against the published file as it stands now."""
    pub = load(CHANNELS, None)
    layer = load(LAYER, None)
    if not pub or 'matches' not in pub:
        sys.exit('match_channels.json not found')
    if not layer:
        sys.exit('no layer at %s - run --fetch first' % LAYER)
    ms = pub['matches']
    no_chan = [m for m in ms if not any((p.get('channel') or '').strip() for p in (m.get('pairs') or []))]
    not_yet = [m for m in ms if m.get('channel_state') == 'not_yet']
    out = {'published': {'fixtures': len(ms), 'no_channel': len(no_chan), 'not_yet': len(not_yet)},
           'layer': layer.get('counts') or {}, 'fills': 0, 'fills_of_no_channel': 0, 'fills_of_not_yet': 0,
           'conflicts': 0, 'agreed': 0, 'unmatched_layer_rows': 0, 'rows': []}
    for rec in layer.get('matches') or []:
        ch = (rec.get('channel') or '').strip()
        if not ch:
            continue
        row, how = find_row(rec, pub)
        if row is None:
            out['unmatched_layer_rows'] += 1
            continue
        incumbent, inc_source = incumbent_of(row)
        is_no_chan = not any((p.get('channel') or '').strip() for p in (row.get('pairs') or []))
        same = bool(incumbent) and channel_key(incumbent) == channel_key(ch)
        item = {'fixture': '%s - %s' % (rec.get('home'), rec.get('away')), 'kickoff_utc': rec.get('kickoff_utc'),
                'competition': rec.get('competition'), 'channel': ch, 'commentator': rec.get('commentator'),
                'published_channel': incumbent, 'published_source': inc_source,
                'published_state': row.get('channel_state'), 'no_channel': is_no_chan, 'agrees': same,
                'joined_by': how}
        if same:
            out['agreed'] += 1
        elif incumbent:
            out['conflicts'] += 1
        else:
            out['fills'] += 1
            out['fills_of_no_channel'] += 1 if is_no_chan else 0
            out['fills_of_not_yet'] += 1 if row.get('channel_state') == 'not_yet' else 0
        out['rows'].append(item)
    print(json.dumps({k: v for k, v in out.items() if k != 'rows'}, ensure_ascii=False, indent=1))
    for r in out['rows']:
        tag = 'AGREE' if r['agrees'] else ('CONFLICT' if r['published_channel'] else 'FILL')
        print('  %-8s %-38s %-24s published=%s' % (tag, r['fixture'][:38], (r['channel'] or '')[:24],
                                                   r['published_channel'] or '-'))
    return 0


def main():
    args, mode = {}, 'fetch'
    i = 1
    while i < len(sys.argv):
        a = sys.argv[i]
        if a in ('--fetch', '--apply', '--report'):
            mode = a[2:]
        elif a in ('--page', '--page-url', '--read-at', '--site-offset', '--tolerance'):
            i += 1
            args[a] = sys.argv[i]
        else:
            args[a] = True
        i += 1
    if mode == 'apply':
        return apply_layer(args)
    if mode == 'report':
        return report(args)
    return fetch(args)


if __name__ == '__main__':
    sys.exit(main())
