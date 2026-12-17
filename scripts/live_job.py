#!/usr/bin/env python3
"""Hourly refresh of match_live.json for matches near kickoff.

Two ways to read a row that the window will never offer again (owner 2026-12-17, after 22 rows sat scheduled long
after their kickoff):

  --frozen        the rows whose kickoff is long past and whose state is still scheduled/not_started. One listing
                  per DAY that has such a row (never every day), then one page per row from the URLs that listing
                  prints. A day's listing is one GET however many frozen rows sit on it.
  --match KEY --url PAGE
                  one row from one named page, when no listing prints it. This is the path for a single frozen row
                  whose page the owner can name, and it bypasses every window.


Politeness (fixed by the data owners): honest UA, ONE GET per page, 62 s between GETs, static HTML only, no ysscores
live endpoints, stop at once on 403/429. At most MAX_PAGES GETs per run (the run is hourly, so the ceiling is ~55/h).
Nothing is guessed: a field that the page does not print stays null. Parsing follows the schedule owner's ys_extract.py.
Usage: live_job.py [--max-pages N] [--pause SECONDS] [--now ISO] [--offline] [--skip-match-live]
  (offline = no GETs, rebuild from files only; skip-match-live = leave match_live.json to the scores owner:
   the owner publishes a fresher two-source-verified file every 5 minutes, this job must not overwrite it)
"""
import argparse, datetime as dt, html, json, os, re, sys, time, urllib.error, urllib.parse, urllib.request

from feed_stamp import save_feed
from live_identity import row_canon, row_ids, row_key, match_id_of_row
import resolve_channel_ids as R
import name_corrections  # the Arabic name table, one owner for both lanes
import team_names  # one name per team id, decided once
import name_the_s365_id  # one place names the 365 match number, so the eight writers cannot disagree
import team_display_names  # the qualifier when two ids print the same name
from refresh_channels import repair_doubled_qualifier  # one qualifier where two were written, one copy of the rule
from net_url import quote_url  # a url that carries text is quoted before it reaches the network
from write_attempt import nonnull, record_refusal, write_attempt  # the one attempt record every guard writes

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIST_URL = 'https://www.ysscores.com/ar/fixtures'
UA = 'Mozilla/5.0 (compatible; MadridTV-personal-app; +personal use)'
T = lambda s: html.unescape(re.sub(r'\s+', ' ', re.sub('<[^>]+>', '', s))).strip()
FINISHED = ('انتهت', 'نهاية المباراة', 'انتهى', 'ركلات الترجيح', 'بعد التمديد')
LIVE = ('الشوط', 'استراحة', 'التمديد', 'ركلات')


class Stop(Exception):
    pass


class Skip(Exception):
    pass


def iso(t):
    return t.strftime('%Y-%m-%dT%H:%M:%SZ')


def load(path):
    with open(path, encoding='utf8') as f:
        return json.load(f)


def dump(path, obj):
    with open(path, 'w', encoding='utf8') as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


def parse_iso(s):
    if not s:
        return None
    try:
        return dt.datetime.fromisoformat(s.replace('Z', '+00:00')).astimezone(dt.timezone.utc)
    except ValueError:
        return None


def kickoff_passed_s(kickoff_utc, now):
    """Seconds since the fixture's own kickoff, or None while the time is still ahead.

    A fact about the row, not a state on it: a row whose time passed with no result carries nothing else that says
    the time moved, so every surface that lists what is coming keeps listing it. The surface decides what to draw.
    """
    ko = parse_iso(kickoff_utc)
    if not ko or not now:
        return None
    d = int((now - ko).total_seconds())
    return d if d > 0 else None


def content_without_ages(doc):
    """The rows with the ticking age removed, for the change comparison only.

    kickoff_passed_s moves every run by design, so a file compared on it would rewrite itself every run and the
    version marker would stop meaning anything. The field is still written; it just does not count as news.
    """
    out = dict(doc)
    out['rows'] = [{k: v for k, v in (r or {}).items() if k != 'kickoff_passed_s'}
                   for r in (doc.get('rows') or [])]
    return out


def get(u):
    # بعض الروابط تحمل أسماء فرق/بطولات بحروف غير ASCII (مثل é) — ترميزها قبل الطلب
    u = urllib.parse.quote(u, safe=":/?#[]@!$&'()*+,;=%")
    try:
        return urllib.request.urlopen(urllib.request.Request(quote_url(u), headers={'User-Agent': UA}), timeout=20).read().decode('utf8')
    except urllib.error.HTTPError as e:
        if e.code in (403, 429):
            raise Stop('%s %s' % (e.code, u))
        raise Skip('%s %s' % (e.code, u))
    except (urllib.error.URLError, OSError) as e:
        raise Skip('%s %s' % (type(e).__name__, u))


def list_page(h):
    out = {}
    for m in re.finditer(r'<a\s+href="(https://www.ysscores.com/ar/match/(\d+)/[^"]+)"[^>]*?home_name="([^"]*)"\s+away_name="([^"]*)"', h, re.S):
        out.setdefault(m.group(2), m.group(1))
    return out


def list_page_pairs(h):
    """(home_team_id, away_team_id) -> match url, from the same anchors list_page reads.

    2026-12-08 (owner): a channel row that never carried a ys match id keys its fixture on the two TEAM ids
    (2026-12-08|15:00|ys:101747|ys:205190 is Talaea El Gaish v Wadi Degla, whose real ys match id is 5996772), so
    urls.get('101747') found nothing, the page was never read and read_at_utc stayed null while the tick row sat
    there saying NS. The fixtures page prints both team links on the same anchor as the match url, so the pair
    resolves what the single id cannot.
    """
    out = {}
    for m in re.finditer(r'<a\s+href="(https://www.ysscores.com/ar/match/(\d+)/[^"]+)"[^>]*?home_link="[^"]*?/team/(\d+)/[^"]*"[^>]*?away_link="[^"]*?/team/(\d+)/[^"]*"', h, re.S):
        out.setdefault((m.group(3), m.group(4)), m.group(1))
    return out


def ys_pair(m):
    """The two team ids a fixture key carries in its ys: slots, or None when the key is not that shape."""
    parts = [p[3:] for p in str(m.get('match_key') or '').split('|') if p.startswith('ys:')]
    return (parts[0], parts[1]) if len(parts) == 2 else None


def target_id(m):
    """The key a row is held under while this run reads it: its ys id, or its fixture key when it has none.

    Measured 2026-12-17: 18 of the 20 frozen rows carry no ys_match_id at all - they arrived from the channels file
    keyed on two team ids - so keying the read on the field put every one of them under the same empty key and the
    read loop could not reach any of them.
    """
    return str(m.get('ys_match_id') or 'k|%s' % (m.get('match_key') or ''))


def match_id_of(url, fallback):
    """The ys match id a page url carries; the row's own id is not one when the row is keyed on team ids."""
    m = re.search(r'/match/(\d+)/', str(url or ''))
    return m.group(1) if m else fallback


def live_match_id(value, match_key, source_url=None):
    """The match id this row can prove, or None when the number it carries is one of its own two team ids.

    Owner 2026-12-09 (parent 13:24): this lane filled ys_match_id from the first `ys:` part of the match key
    whenever the feed row carried none, and the first `ys:` part is the home team id. 69 of the 340 published
    rows carried a team id where a match id belongs, and that number is copied into match_stats.json (68) and
    kickoff_map.json (34), which read this file, so one wrong number here is three wrong files there.

    A number equal to one of the fixture's own two team ids is not a match id by definition. The row's own page
    url carries the real id on all 69 of them (`/match/<id>/`), so that is where it is read from; a row whose url
    carries none keeps an EMPTY field rather than a wrong one. Empty is visible in the health check - a team id
    reads as correct and survives every check that asks whether the field is filled.
    """
    return match_id_of_row({'match_key': match_key, 'source_url': source_url}, value, fill_from_url=True)


def result_block(h, cls):
    """The page's result block for one class, cut where the next block starts.

    Owner 2026-12-08 (parent): the page prints the same result in two shapes, and only one of them carries ids.
    A finished match prints `<div class="main-result"><b>1</b><span>انتهت المباراة</span><b>0</b></div>` with no
    id at all, so reading `id="home-score-<mid>"` alone found nothing on every finished page and the row kept
    saying not_started with no score. A live match prints `<b id="home-score-<mid>">`. The block is cut at the
    next team/result block because a non-greedy `</div>` stops early on the live shape, which nests a div.
    """
    i = h.find('class="%s"' % cls)
    if i < 0:
        return None
    j = len(h)
    for stop in ('class="left-team', 'class="right-team', 'class="other-result"'):
        k = h.find(stop, i + 10)
        if k >= 0:
            j = min(j, k)
    return h[i:j]


def block_numbers(block):
    """The two numbers a result block prints, in order, as text ('' never matches a number)."""
    return [T(x) for x in re.findall(r'<b[^>]*>\s*(\d+)\s*</b>', block or '', re.S)]


def block_status_text(block):
    """The block's own status words: «انتهت المباراة» on a finished page, «الشوط الأول» on a live one."""
    for m in re.finditer(r'<span[^>]*>(.*?)</span>', block or '', re.S):
        t = T(m.group(1))
        if t and re.search(r'[\u0600-\u06FF]', t):
            return t
    return ''


def title_score(h):
    """The score the page's own title/description states, as a last signal behind the visible block."""
    m = re.search(r'<title>[^<]*?(\d+)\s*-\s*(\d+)[^<]*</title>', h, re.S) or \
        re.search(r'<meta name="description"[^>]*content="[^"]*?\u0628\u0646\u062a\u064a\u062c\u0629\s*(\d+)\s*-\s*(\d+)', h)
    return (m.group(1), m.group(2)) if m else None


def parse(h, mid):
    g = lambda p, f=re.S: (re.search(p, h, f) or [None, None])[1]
    r = {}
    r['start_utc'] = g(r'"startDate":"([^"]+)"')
    # the visible score first: the result block prints it in both shapes
    main = result_block(h, 'main-result')
    nums = block_numbers(main)
    r['score_home'] = nums[0] if len(nums) >= 2 else g(r'id="home-score-%s"[^>]*>(\d+)<' % mid)
    r['score_away'] = nums[1] if len(nums) >= 2 else g(r'id="away-score-%s"[^>]*>(\d+)<' % mid)
    # then the title/description; a disagreement is recorded and no score is written, never one side picked
    ts = title_score(h)
    if r['score_home'] is not None and ts and (r['score_home'], r['score_away']) != ts:
        r['score_disagreement'] = {'page': [r['score_home'], r['score_away']], 'title': [ts[0], ts[1]]}
        r['score_home'] = r['score_away'] = None
    elif r['score_home'] is None and ts:
        r['score_home'], r['score_away'] = ts
    # the penalties are a second result, not the score: kept apart so 2-2 never becomes 7-8
    other = result_block(h, 'other-result')
    pn = block_numbers(other)
    if len(pn) >= 2 and '\u062a\u0631\u062c\u064a\u062d' in (other or ''):
        r['pen_home'], r['pen_away'] = pn[0], pn[1]
    r['status_code'] = g(r'id="match_status"[^>]*value="(\d+)"')
    r['status_text'] = block_status_text(main) or T(g(r'id="between-time-%s"[^>]*>(.*?)</span>' % mid) or g(r'id="match-detail-status-end-%s"[^>]*>(.*?)</span>' % mid) or '')
    r['stadium_ar'] = T(g(r'<div class="title">ملعب المباراة</div>\s*<div class="content"><a[^>]*>(.*?)</a>') or '') or None
    r['referee_ar'] = T(g(r'class="match-info-referees__name"[^>]*>(.*?)</a>') or '') or None
    r['league_ar'] = T(g(r'<div class="title">البطولة</div>\s*<div class="content"><a[^>]*>(.*?)</a>') or '') or None
    r['round_ar'] = T(g(r'<div class="title">الجولة</div>\s*<div class="content">(.*?)</div>') or '') or None
    return r


# The page's own hidden status code, read off five pages of different states on 2026-12-08:
# 0 not started, 1 live, 4 finished, 14 postponed. Any other code is not mapped here and falls through to the
# clock, so an unseen code cannot label a match on its own.
RESULT_CODE_STATUS = {'0': 'not_started', '1': 'live', '4': 'finished', '14': 'postponed'}


def status_of(p, start, now):
    """not_started | live | finished | postponed from what the page says, never from whether a score exists.

    Owner 2026-12-08 (parent): a score is not a status. The words first, then the page's own code, then the
    clock, so a finished page that prints 1-0 can no longer be read as not_started and a postponed one is not
    mistaken for a match that has not kicked off yet.
    """
    txt = p.get('status_text') or ''
    if any(w in txt for w in FINISHED):
        return 'finished'
    if any(w in txt for w in LIVE):
        return 'live'
    code = RESULT_CODE_STATUS.get(str(p.get('status_code') or ''))
    if code:
        return code
    if start is None or now < start:
        return 'not_started'
    return 'live' if now < start + dt.timedelta(minutes=165) else 'finished'


def to_int(v):
    return int(v) if v not in (None, '') else None


# Owner 2026-12-17 (parent 19:39 Cairo): a fixture's page states its own kickoff, and this lane already reads it -
# `start` below is `p['start_utc']` - but nothing ever compared it with the row's `kickoff_utc`. So a fixture whose
# source moved it stayed keyed on the old time for ever: measured on Qamishli x Tishreen
# (2026-12-17|13:00|ys:81532653|ys:102073), which the source moved to 24 December 13:00Z while the row went on
# saying 17 December - and because the candidate window is computed from the scheduled kickoff, the row left the
# window at 15:45Z and was never read again. A row that says `scheduled` for a match that moved a week is worse than
# one that says it does not know.
KICKOFF_MOVED_MIN = 30      # minutes: below this a source's clock drift is not a reschedule
POSTPONED_SHIFT_H = 6       # hours: a kickoff moved this far is a postponement, not a correction


def kickoff_moved(row, page_start, now=None):
    """(from_utc, to_utc, hours) when the page's own kickoff disagrees with the row's, else None.

    The page is the source that played the match; the row's kickoff came from a listing that may be days old. A
    difference under KICKOFF_MOVED_MIN is left alone: two clocks reading the same kickoff minutes apart is not news,
    and re-keying on it would rewrite the row's identity every cycle.
    """
    old = parse_iso((row or {}).get('kickoff_utc'))
    new = parse_iso(page_start)
    if not old or not new:
        return None
    hours = (new - old).total_seconds() / 3600.0
    if abs(hours) * 60.0 < KICKOFF_MOVED_MIN:
        return None
    # Measured 2026-12-17 on الهلال x أبها (2026-12-17|17:30|ys:2529|ys:150414): the row started on time and was
    # read live at 17:31Z, and the finished page printed start_utc 16:00Z - so an earlier start on a fixture that has
    # already kicked off is the page's own start field disagreeing, not a reschedule. Re-keying on it moves a row the
    # centre and the app join on (date + the two team ids) and orphans it, which is the mismatch this lane is here to
    # remove. A fixture that has not started yet still moves either way.
    if hours < 0 and old <= (now or dt.datetime.now(dt.timezone.utc)):
        return None
    return (str(row.get('kickoff_utc')), iso(new), hours)


def row_from_feed(m):
    pair = (m.get('pairs') or [{}])[0]
    # owner 2026-12-07: the app joins on (date, home_id, away_id); this rebuild is the other writer of
    # match_live.json, so the ids are derived here too, from data that already names the club
    hid, aid = row_ids({}, m)
    # owner 2026-12-07 (parent): the key comes from the ids when the row has them, not from the feed's string. This
    # rebuild used to copy match_channels' name-shaped key over every row, so the re-key live_from_lane had just
    # applied was wiped by the next hourly rebuild.
    key, shape = row_key(m.get('date'), m.get('kickoff_utc'), hid, aid, m.get('match_key'))
    return {
        'match_key': key, 'match_key_shape': shape,
        'ys_match_id': live_match_id(m.get('ys_match_id'), m.get('match_key'), m.get('source_url')),
        'date': m.get('date'),
        'home_id': hid, 'away_id': aid,
        'canon': row_canon({'kickoff_utc': m.get('kickoff_utc')}, hid, aid),
        'kickoff_utc': m.get('kickoff_utc'), 'home_ar': m.get('home_name_ar') or m.get('home'),
        'away_ar': m.get('away_name_ar') or m.get('away'), 'competition_ar': m.get('competition'),
        'status': 'not_started', 'minute': None, 'minute_text': None, 'score_home': None, 'score_away': None,
        'stadium_ar': None, 'referee_ar': None, 'channel_ar': pair.get('channel'), 'commentator_ar': pair.get('commentator'),
        'state': 'feed_only', 'source_url': None, 'read_at_utc': None,
    }


def priority(m, row, now):
    """Lower runs first: live now, then next 24h with a hole (stadium/referee/never read), then the stalest."""
    ko = parse_iso(m.get('kickoff_utc'))
    read = parse_iso(row.get('read_at_utc'))
    if ko <= now <= ko + dt.timedelta(minutes=165) or str(row.get('status') or '') in UNSETTLED_STATES:
        return (0, ko)
    # Owner 2026-12-08 (parent): a fixture that has kicked off and still says not_started has not been read since
    # the whistle, whatever its last read time was. 34 of today's 36 fixtures were read once before kickoff - the
    # preseed - and then ranked below everything else, so they waited out a whole cycle while they were being
    # played. This ranks them with the live rows. It cannot loop forever: the candidate window already stops
    # offering a fixture three hours after its kickoff.
    if ko and ko <= now and str(row.get('status') or '').strip().lower() == 'not_started':
        return (0, ko)
    hole = not row.get('stadium_ar') or not row.get('referee_ar') or read is None
    stale = read is None or now - read > dt.timedelta(hours=6)
    if hole or stale:
        return (1, ko)
    return (2, read)


def guard_shrink(new_count, old_count, allow=False, published_stamp=None, run=None):
    """Refuse a rebuild that loses a large share of the published live rows in one go.

    Owner 2026-12-07 (parent): running this job offline on the tree produced a 2-row match_live.json against the
    284-row file that was being served - every live score in the app would have vanished at once, and the app would
    have looked broken rather than empty. A rebuild may drop rows as fixtures leave its window, so a small drop is
    normal; a large one has to be deliberate, which is what --allow-shrink is for.

    Owner 2026-12-07 (parent), later the same day: this guard stays strict. The 13:15Z run of refresh-live built 2
    rows over 262 and the guard refused it, and that refusal was right - the drop was real, and a tolerance wide
    enough to wave through 262 to 260 would have waved through the wipe as well. What was wrong was where the guard
    spoke: it ran before the --skip-match-live branch, so a run that never writes match_live.json was failed by a
    guard about a file it does not touch, and the whole run died with it. A guard only speaks for a write the run
    would actually make (see run()). The refusal is also an alarm rather than a line in a log: it names the served
    file's own stamp, both row counts and the run it happened in, and it fails the step.
    """
    if allow or not old_count:
        return None
    allowed = max(5, int(old_count * 0.1))
    if new_count < old_count - allowed:
        return ('refusing to publish %d live rows over the %d already published (served stamp %s, run %s): a '
                'rebuild that loses %d rows at once takes every live score with it. Pass --allow-shrink when the '
                'drop is real.'
                % (new_count, old_count, published_stamp or 'unknown', run or 'unknown', old_count - new_count))
    return None


# The worker's own serve-time stamper and the mirror (scripts/live_from_lane.py) both call 300 s the line between
# live and stale. This writer uses the same number so three writers cannot disagree about one document.
LANE_STALE_S = 300
# The app's own freshness gate, named here so this lane reports the number the screen decides on and not a
# different one: `LiveMatch.kt` MINUTE_MAX_AGE_SECONDS = 120. A row older than this is not fresh, whatever the
# file's own age says.
MINUTE_MAX_AGE_SECONDS = 120


def lane_utc(s):
    """An ISO instant from a published header, or None. The lane writes both '...Z' and '...123Z'."""
    if not s:
        return None
    try:
        d = dt.datetime.fromisoformat(str(s).replace('Z', '+00:00'))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)


TICKS = os.path.join(ROOT, 'live_ticks.json')
# Owner 2026-12-08 (parent): a tick is keyed by the fixture and nothing else. The published file carried `k1` and
# `k3` - development keys that are not matches - and merging rows into the file kept them and their header alive.
# Anything that is not date|time|ys:x|ys:y never enters the map, and the keys already in it are filtered on read.
MINUTE_HEAD = re.compile(r'^\s*(\d{1,3})')


def tick_minute(value):
    """The minute as a number, or None. `minute` is a number field and the app reads it as one.

    Owner 2026-12-08 (parent): 33 rows carried Arabic text in `minute` («انتهت المباراة»), and a string in a numeric
    field is a wrong render or a crash on the screen. A state belongs in `status`, which already carries FT/LIVE/NS;
    the printed text is kept beside it in `minute_text` for anything that wants to show it.
    """
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    m = MINUTE_HEAD.match(str(value or ''))
    return int(m.group(1)) if m else None


TICK_KEY = re.compile(r'^\d{4}-\d{2}-\d{2}\|\d{1,2}:\d{2}\|ys:\d+\|ys:\d+$')
TICK_STATUS = {'finished': 'FT', 'live': 'LIVE', 'not_started': 'NS', 'postponed': 'POSTPONED'}
TICK_TEXT = {'FT': 'Ended', 'LIVE': 'Live', 'NS': 'Not started', 'POSTPONED': 'Postponed'}


def write_ticks(rows, now, read_error=None):
    """Publish live_ticks.json from the rows this run read, merged over the published map.

    Owner 2026-12-08 (parent): the app reads live_ticks.json for the live state and never reads match_live.json, and
    the only writer of the tick map was the worker's poller. While the worker answers 429 the screen stood still
    even after this job wrote a fresh match_live.json, so the fallback proved nothing. The shape is the poller's own
    (same keys, same generated_utc), and every match already in the file keeps its row: a run adds the state it
    read and never shrinks the map.
    """
    prev = load(TICKS) if os.path.exists(TICKS) else {}
    stamp = now.strftime('%Y-%m-%dT%H:%M:%S.') + '%03dZ' % (now.microsecond // 1000)
    matches = {k: v for k, v in (prev.get('matches') or {}).items() if TICK_KEY.match(str(k))}
    touched = 0
    for r in rows:
        # 2026-12-08 (owner): canon is the ISO form (2026-12-08T15:00:00Z|ys:a|ys:b) since 4e77ac2c, and TICK_KEY
        # only accepts the tick form (2026-12-08|15:00|ys:a|ys:b). Taking canon first skipped EVERY row: fed the 352
        # published rows this loop touched 0 and the tick map stayed frozen at its 11:07:23Z body while the header
        # moved. The first shape that is a tick key wins, match_key before canon.
        key = next((k for k in (r.get('match_key'), r.get('canon')) if k and TICK_KEY.match(str(k))), None)
        if not key:
            continue
        e = dict(matches.get(key) or {})
        status = TICK_STATUS.get((r.get('status') or '').strip().lower())
        if status:
            e['status'] = status
            e['status_text'] = TICK_TEXT.get(status)
            e.setdefault('status_source', 'live_job')
        if r.get('minute'):
            e['minute'] = tick_minute(r.get('minute'))
            e['minute_text'] = r.get('minute')
            e['minute_at'] = stamp
        for src, dst in (('score_home', 'home_goals'), ('score_away', 'away_goals')):
            if r.get(src) is not None:
                e[dst] = r.get(src)
        for f, v in (('held_events', 0), ('events', []), ('seen_by', []), ('shootout', None), ('stale', False),
                     ('score_state', None), ('last_event_seq', 0), ('covered_by', {}), ('confidence', {}),
                     ('minute', None), ('minute_text', None), ('minute_at', None)):
            e.setdefault(f, v)
        e.setdefault('score_source', 'ys_page')
        if e.get('score_is_current') is None:
            e['score_is_current'] = r.get('score_is_current')
        e.setdefault('coverage', 'score_only')
        # the instant this row's score was read, carried on the tick row so the age below has something to
        # measure. A row that was never read (the preseed at :268 carries read_at_utc None) keeps no clock.
        if r.get('read_at_utc'):
            e['score_read_at_utc'] = r.get('read_at_utc')
        # a read that was attempted and failed leaves its instant on the row, so the state below can name it
        # instead of filing it with the rows nobody ever read.
        if r.get('score_read_failed_at'):
            e['score_read_failed_at'] = r.get('score_read_failed_at')
        if matches.get(key) != e:
            touched += 1
        matches[key] = e
    keys = dict(prev.get('ticks_keys') or {})
    keys['total'] = len(matches)
    # Owner 2026-12-08 (parent): age_s and stale_ms were written as 0 on every publish, and last_poll_utc as the
    # run's own instant, whatever the map actually held. A merged map keeps rows from earlier polls, so a document
    # that says "polled just now, age 0" lies about every row it did not touch. The poll time is this run's instant
    # only when this run read rows; otherwise the published one is carried, and the age is measured from it.
    if now.tzinfo is None:
        now = now.replace(tzinfo=dt.timezone.utc)
    polled = stamp if rows else prev.get('last_poll_utc')
    # 2026-12-08 (owner): generated_utc is when these bytes were built, not when this run wrote them. It was set to
    # the write instant on every publish, so age_s came out 0 by construction and lane_state could only ever say
    # live: at 13:25Z the served file claimed generated_utc 13:25:04Z, age_s 0 and lane_state live over a matches
    # map byte-identical to the 11:07:23Z one. The stamp now moves only when this run changed a row; every other
    # run carries the published one and reports the real age, so a frozen file says it is frozen.
    # 2026-12-08 (owner, this cycle): when this run read nothing, the age is measured from the published stamp -
    # generated_utc first, then the published poll time - and it is None when the file carries neither, because a
    # file with no poll behind it has no age to report. Falling back to the write instant there would put age_s 0
    # on a file nobody polled, which is the claim this change exists to remove. generated_utc still gets the
    # write instant so the field itself is never null.
    built = stamp if touched else (prev.get('generated_utc') or prev.get('last_poll_utc'))
    built_at = lane_utc(built)
    age = None if built_at is None else max(0, int((now - built_at).total_seconds()))
    # The age of a row's score is the age of the read behind it, not the age of this file. generated_utc and age_s
    # move every time these bytes are rebuilt, so a row whose score has not been re-read for an hour still read as
    # fresh: 236 rows shared one age, all of them passing a 120-second gate. Each row now carries the instant its
    # score was read and the seconds since, measured on every publish for every row in the map, carried rows
    # included. A row with no read clock behind it reports None: 0 would say "read just now" when nothing was read.
    for e in matches.values():
        _read = lane_utc(e.get('score_read_at_utc'))
        e['score_read_age_s'] = None if _read is None else max(0, int((now - _read).total_seconds()))
        # Three states, not one. Owner 2026-12-13 (parent): a missing key, a null and a failed read are three
        # different facts and none of them is fresh - the first says the guard was never wired, the second says it
        # is wired and there is no read, the third says a read was attempted and failed. `score_read_age_s: null`
        # alone covers the last two, so the row says which one it is beside it.
        if _read is not None:
            e['score_read_state'] = 'read'
        elif e.get('score_read_failed_at'):
            e['score_read_state'] = 'read_failed'
        else:
            e['score_read_state'] = 'never_read'
    _ages = [e.get('score_read_age_s') for e in matches.values()]
    _over = sum(1 for a in _ages if a is not None and a > MINUTE_MAX_AGE_SECONDS)
    _none = sum(1 for a in _ages if a is None)
    print('row read age: %d row(s) older than %d s, %d with no read clock, %d inside it (file age %s s)'
          % (_over, MINUTE_MAX_AGE_SECONDS, _none, len(_ages) - _over - _none, age))
    doc = {'schema': prev.get('schema') or 1,
           'build': prev.get('build') or 'live_job',
           'generated_utc': built or stamp,
           'served_at_utc': stamp,
           'served_from': 'repo',
           'age_s': age,
           'stale_ms': None if age is None else age * 1000,
           'last_poll_utc': polled,
           'paused': False,
           'lane_state': 'stale' if (age is None or age > LANE_STALE_S) else 'live',
           'last_read_error': None if rows else (read_error or prev.get('last_read_error')),
           # Owner 2026-12-16 15:22Z, measured on mirror run 49831602521: this path wrote `[]` over the 11 rows
           # origin/main carried, and the content guard refused every push for it -
           #   live_ticks.json (rows:source_degraded): {'base_rows': 11, 'local_rows': 0, 'missing_rows': 11}
           # with OWSR_3, SPLHD, ZTT9I, ahlinews7, arab_football, c77m2, connecttechnologyplus, infosat44,
           # koraa_plus11, mercato077 and news_koora. This path does not measure degradation, so an empty list
           # is not 'none degraded' - it is 'not measured here', and writing it deletes the rows that did.
           # The previous document's list is carried forward instead.
           'source_degraded': prev.get('source_degraded') or [],
           'matches': matches,
           'ticks_keys': keys,
           'updated': iso(now),
           'updated_at': iso(now)}
    # Owner 2026-12-13 (parent): the fallback writer publishes the same two facts the mirror does, from the same
    # one definition - a file built by this path is not allowed to be the one that hides a blocked lane.
    # Owner 2026-12-16 15:23 (parent): say out loud what was kept, because a field this path does not write is
    # exactly the field a reader will assume it measured.
    print('source_degraded: preserved %d row(s) from the previous document (the mirror does not write this field)'
          % len(doc.get('source_degraded') or []))
    dump(TICKS, doc)
    return touched


RETRY_AFTER_S = 45
RETRY_ATTEMPTS = 3


def reread_null_scores(rows, fetch, sleep, pause, offline=False):
    """A live page whose score is still null is re-read: 0-0 arrives a minute late, not never.

    Owner 2026-12-08 (parent): 2026-12-08|15:00|ys:101747|ys:205190 was read at 15:05:51Z as live with no score,
    and the same page carried 0-0 three minutes later. The page renders the score after the whistle, so a single
    read of a live match can miss the result it is showing a minute later. A live row with no score is read again
    after 45 s, up to three attempts in all; what is still null after that is marked `score_null_after_retries`,
    which says the source is late rather than that this run never looked.

    These reads are counted apart from the page budget: they are a second pass over a handful of pages already
    read, not more pages, and the count is reported so the cost per hour is a number and not a guess.
    """
    out = {'pages': 0, 'attempts': 0, 'filled': 0, 'still_null': 0}
    if offline:
        return out
    pending = [r for r in rows.values()
               if r.get('status') == 'live' and r.get('score_home') is None and r.get('source_url')]
    out['pages'] = len(pending)
    for _ in range(RETRY_ATTEMPTS - 1):
        if not pending:
            break
        sleep(RETRY_AFTER_S)
        still = []
        for r in pending:
            url = r['source_url']
            out['attempts'] += 1
            try:
                sleep(pause)
                p = parse(fetch(url), match_id_of(url, r.get('ys_match_id')))
            except Skip:
                still.append(r)
                continue
            if p.get('score_home') is None:
                still.append(r)
                continue
            _st = status_of(p, parse_iso(p.get('start_utc')), dt.datetime.now(dt.timezone.utc))
            _mt = (p['status_text'] or None) if _st == 'live' else None
            r.update(status=_st, minute=tick_minute(_mt), minute_text=_mt,
                     score_home=to_int(p['score_home']), score_away=to_int(p['score_away']),
                     read_at_utc=iso(dt.datetime.now(dt.timezone.utc)))
            r.pop('score_null_after_retries', None)
            out['filled'] += 1
        pending = still
    for r in pending:
        r['score_null_after_retries'] = True
        out['still_null'] += 1
    if out['pages']:
        print('score retries: %d live row(s) with no score, %d extra read(s), %d filled, %d still null'
              % (out['pages'], out['attempts'], out['filled'], out['still_null']))
    return out


# A row whose own state says the fixture has not settled. The window below is computed from the scheduled kickoff,
# which is the one time a delayed match does not keep: a fixture that started 90 minutes late leaves a 3-hour window
# while it is still being played, and the row then freezes at whatever the last read said. These two names are the
# published states that mean "not over", and they are what makes the window follow the state instead of the clock.
UNSETTLED_STATES = ('delayed', 'live')
UNSETTLED_WINDOW_HOURS = 6   # the same outer bound the live worker uses for a schedule-built row
# the worker's own window before it stops calling a fixture delayed
DELAYED_MAX_MINUTES = 180


# Owner 2026-12-17 (parent 20:01 Cairo): a row that left the read window with no final state is never read again -
# not by the window (it is outside it), not by the listing (today's fixtures do not print a match from last week).
# Measured that evening: 22 rows in match_live.json were `scheduled`/`not_started` long after their kickoff, 18 of
# them carrying `status_note: delayed`, and 21 of the 22 had no page URL recorded anywhere. `--frozen` is the read
# path for them: one listing per DAY that has a frozen row (never every day), then one page per row from the URLs
# that listing prints.
DATE_LISTING_URL = 'https://www.ysscores.com/ar/match_date_to?%s'   # 'December 13,2026'
FROZEN_AFTER_KO_MIN = 165


def frozen_rows(published, now):
    """Published rows whose kickoff is long past and whose state is still scheduled/not_started."""
    out = []
    for r in published or []:
        if not isinstance(r, dict):
            continue
        st = str(r.get('status') or '').strip().lower()
        ko = parse_iso(r.get('kickoff_utc'))
        if not ko or st not in ('scheduled', 'not_started'):
            continue
        if now > ko + dt.timedelta(minutes=FROZEN_AFTER_KO_MIN):
            out.append(r)
    return out


def frozen_dates(rows):
    """The days a frozen row sits on, each once. A day with no frozen row is never read."""
    return sorted({str(r.get('kickoff_utc'))[:10] for r in rows or [] if r.get('kickoff_utc')})


def date_listing(fetch, dates, urls, pair_urls):
    """One GET per date, and every URL it prints goes into the maps the read loop already uses.

    Returns [(date, urls found or the failure), ...] so the run says which day it read and how much came back. The
    listing prints the whole day at once, so a day with forty frozen rows is still one GET for the listing.
    """
    read = []
    for d in dates or []:
        try:
            day = dt.datetime.strptime(d, '%Y-%m-%d')
        except (TypeError, ValueError):
            read.append((d, 'not a date'))
            continue
        query = '%s %d,%d' % (day.strftime('%B'), day.day, day.year)
        try:
            page = fetch(DATE_LISTING_URL % query)
        except Exception as e:  # noqa: BLE001 - a day that cannot be read is reported, not fatal
            read.append((d, 'failed: %r' % (e,)))
            continue
        got, pairs = list_page(page), list_page_pairs(page)
        for k, v in got.items():
            urls.setdefault(k, v)
        for k, v in pairs.items():
            pair_urls.setdefault(k, v)
        read.append((d, len(got) + len(pairs)))
    return read


TEAM_PAGE_URL = 'https://www.ysscores.com/ar/team/%s'
# one --frozen run reads at most this many frozen rows: the parent's cap is one attempt, not a sweep of every
# unread row in the file.
FROZEN_READ_CAP = 20
# one GET per team, and a frozen fixture needs two of them: 43 team ids sit behind the 22 frozen rows, so a cap of
# 12 covered six fixtures and left the rest with no page to read (measured 2026-12-17: 6 pages read, 25 targets with
# no url). The cap stays a cap: one attempt, and the run does not walk the whole file.
FROZEN_TEAM_CAP = 24


def team_page_urls(fetch, team_ids, urls, pair_urls, cap=12):
    """One GET per team, for the rows no listing can name.

    Owner 2026-12-17 (parent 20:08 Cairo): "جرّب صفحة البطولة وصفحة الفريق عند ysscores... سقف: محاولة واحدة لكل
    بطولة". The competition path answers 404 and a past day's listing answers 405, but a team page answers 200 after
    a 301 to its slug and prints its own match links - measured on ys:102073, 15 links including the Qamishli page
    this lane had to be handed by hand. One GET per team, capped, and every URL it prints goes into the same maps.
    """
    read = []
    for tid in list(dict.fromkeys([str(t) for t in (team_ids or []) if t]))[:cap]:
        try:
            page = fetch(TEAM_PAGE_URL % tid)
        except Exception as e:  # noqa: BLE001 - a team page that cannot be read is reported, not fatal
            read.append((tid, 'failed: %r' % (e,)))
            continue
        got, pairs = list_page(page), list_page_pairs(page)
        for k, v in got.items():
            urls.setdefault(k, v)
        for k, v in pairs.items():
            pair_urls.setdefault(k, v)
        read.append((tid, len(got) + len(pairs)))
    return read


def mark_a_frozen_row_unknown(rows, now):
    """A row whose kickoff is long past and that nothing could read is unknown, with the reason written.

    Owner 2026-12-17 (parent 20:08 Cairo): "لو مطلعتش: وقّف. الـ20 يتكتب عليهم unknown مع سبب مكتوب
    (no_old_date_source) - مش يفضلوا delayed... «مش معروف» شاشة مقبولة، و«متأخرة» لماتش خلص من ساعتين كدبة."

    A row read AFTER its kickoff that still says scheduled is the same lie as delayed: nothing has stated a state
    and the clock says the fixture is over. It keeps what it used to say in status_before_unknown, and the note names
    the reason so a reader can tell "we could not look" from "we looked and do not know".
    """
    marked = 0
    for r in rows or []:
        st = str(r.get('status') or '').strip().lower()
        ko = parse_iso(r.get('kickoff_utc'))
        if not ko or st not in ('scheduled', 'not_started', 'delayed'):
            continue
        if now <= ko + dt.timedelta(minutes=FROZEN_AFTER_KO_MIN):
            continue
        # a page read after the kickoff is a source statement, not our ignorance: the row says what the source said
        # at that moment and this marker has nothing to add. Only a row nothing looked at since its kickoff is
        # unknown, which is the fact the note describes.
        _read = parse_iso(r.get('read_at_utc'))
        _ref = _read if (_read and _read >= ko) else ko
        if now <= _ref + dt.timedelta(minutes=FROZEN_AFTER_KO_MIN):
            continue
        r['status_before_unknown'] = r.get('status')
        r['status'] = 'unknown'
        if _read and _read >= ko:
            r['status_note'] = ('stale_read: the last read of this fixture was %s and it said %s, %d min after the '
                                'kickoff - nothing has looked since, so the state is unknown rather than what that '
                                'one read said' % (r.get('read_at_utc'), r.get('status_before_unknown'),
                                                   int((_read - ko).total_seconds() / 60)))
        else:
            r['status_note'] = ('no_old_date_source: the kickoff passed %d min ago and no source could be read for '
                                'this fixture - the listing for its day is not reachable and no page was found for '
                                'it, so the state is unknown rather than scheduled or delayed'
                                % int((now - ko).total_seconds() / 60))
        r['status_as_of'] = r.get('read_at_utc')
        # the keys stay, empty: the schema says minute is a number or null, and a reader that indexes the field
        # should not have to test whether this row has it.
        r['minute'] = None
        r['minute_text'] = None
        marked += 1
    return marked


def in_window(m, prev, now, only=None, mid=None):
    """Whether this fixture is a candidate for a read on this run.

    The scheduled window is three hours back and a day forward. A fixture whose published row is still unsettled
    stays a candidate past that, up to six hours after its kickoff, because the thing that ended the window was the
    clock and the thing that says it is over is the source. `only` is an explicit request for one row: it bypasses
    every window, which is what makes a single suspicious row re-readable without a full pass.
    """
    ko = parse_iso(m.get('kickoff_utc'))
    if only:
        want = str(only)
        return want in (str(m.get('match_key') or ''), str(m.get('ys_match_id') or ''), str(mid or ''))
    if not ko:
        return False
    if now - dt.timedelta(hours=3) <= ko <= now + dt.timedelta(hours=24):
        return True
    prev = prev or {}
    unsettled = (str(prev.get('status') or '') in UNSETTLED_STATES
                 or str(prev.get('status_note') or '') == 'delayed')
    if not unsettled:
        return False
    # Owner 2026-12-13 (parent): `delayed` stops being true 180 minutes after the kickoff was due - the same window
    # the worker uses before it marks a row unknown. Past it the row is not unsettled any more, so it is not read
    # again on the strength of a word that cannot still be true; it falls back to the plain schedule window.
    if str(prev.get('status_note') or '') == 'delayed':
        return bool(now - dt.timedelta(minutes=DELAYED_MAX_MINUTES) <= ko <= now)
    return bool(unsettled and now - dt.timedelta(hours=UNSETTLED_WINDOW_HOURS) <= ko <= now)


def run(now, max_pages, pause, offline, fetch=get, sleep=time.sleep, skip_match_live=False,
        allow_shrink=False, merge_published=False, read_error=None, only=None, only_url=None, frozen=False):
    feed = load(os.path.join(ROOT, 'match_channels.json'))['matches']
    lp = os.path.join(ROOT, 'match_live.json')
    _published = (load(lp).get('rows') or []) if os.path.exists(lp) else []
    # a row's identity in this run is the number the feed carries, which may be one of its own team ids; the
    # published ys_match_id is guarded (live_match_id), so the published file can no longer be the lookup key.
    # match_key is the fallback key: it is the fixture's identity in both files and it does not change here.
    old = {str(r.get('ys_match_id') or ''): r for r in _published if r.get('ys_match_id')}
    old_by_key = {r.get('match_key'): r for r in _published if r.get('match_key')}
    # --frozen: the rows that fell out of the window, and one listing per day they sit on
    _frozen = frozen_rows(_published, now) if frozen else []
    _frozen_keys = {r.get('match_key') for r in _frozen}
    if frozen:
        print('frozen rows: %d across %d day(s): %s'
              % (len(_frozen), len(frozen_dates(_frozen)), ', '.join(frozen_dates(_frozen)) or 'none'))
    win = []
    for m in feed:
        ko = parse_iso(m.get('kickoff_utc'))
        # Owner 2026-12-08 (parent): a channel row carries its ys id inside match_key (`date|time|ys:a|ys:b`) and
        # leaves ys_match_id null, so the window test dropped every fixture but the one row that happened to carry
        # the field - a run that read one match out of thirty-six and called it a cycle. The id is taken from the
        # key when the field is empty.
        mid = m.get('ys_match_id')
        if not mid:
            mid = next((p[3:] for p in str(m.get('match_key') or '').split('|') if p.startswith('ys:')), None)
            if mid:
                m = dict(m, ys_match_id=mid)
        _frozen_here = frozen and m.get('match_key') in _frozen_keys
        if mid and (_frozen_here or in_window(m, old.get(str(mid)) or old_by_key.get(m.get('match_key')), now,
                                              only=only, mid=mid)):
            win.append(m)
    rows = {}
    # a row the source moved is published under its new key, so the key it used to carry must not be carried in
    # beside it: measured 2026-12-17 on Qamishli x Tishreen, where the read produced 2026-12-24|13:00|... and the
    # published 2026-12-17|13:00|... stayed as a second row for the same fixture.
    _moved_from_keys = set()
    for m in win:
        base = row_from_feed(m)
        _rowkey = str(m.get('ys_match_id') or '')
        prev = (old.get(_rowkey) if _rowkey else None) or old_by_key.get(base.get('match_key'))
        if prev:
            for k in ('status', 'minute', 'minute_text', 'score_home', 'score_away', 'stadium_ar', 'referee_ar', 'state', 'source_url', 'read_at_utc', 'score_null_after_retries'):
                base[k] = prev.get(k)
            # a row carried from the published file recovers its id from its own url too: the 69 rows that carry
            # a team id today have /match/<id>/ in source_url, so the first run after this change publishes the
            # real id on all of them instead of waiting for each one to be read again.
            base['ys_match_id'] = live_match_id(base.get('ys_match_id'), base.get('match_key'), base.get('source_url'))
            name_the_s365_id.stamp([base], default_source='live_match_id')
        rows[_rowkey] = base
    # Owner 2026-12-17 (parent 20:08): a frozen row is not in today's feed, so it never entered `rows` and the read
    # loop could not see it however many urls the day listing or the team pages printed for it. Measured before this:
    # 3 team pages printed 104 match links and 20 frozen rows stayed unread. The frozen rows join the pool here.
    _held_keys = {r.get('match_key') for r in rows.values()}
    for _m in _frozen:
        # the feed still lists a frozen fixture (the channels file carries every date), so most frozen rows are
        # already in `rows` through the window loop; inserting them again put the same fixture in the file twice.
        if _m.get('match_key') in _held_keys:
            continue
        _tid = target_id(_m)
        if _tid not in rows:
            rows[_tid] = dict(_m)
    stopped = None
    fetched = 0
    skipped = []
    if not offline and win:
        order = sorted(win, key=lambda m: priority(m, rows[target_id(m)], now))
        targets = order[:max_pages]
        # the frozen rows are read after the window's own rows and inside the same page budget: a live fixture is
        # news, a fixture from last week is a repair.
        # a frozen row carries no ys id and the feed row for the same fixture does, so identity here is the fixture
        # key, not the read key: keying on target_id read one fixture twice and published it as two rows with the
        # same match_key (measured 2026-12-17: 22 duplicate keys = the 22 frozen rows).
        _win_ids = {target_id(m) for m in win} | {m.get('match_key') for m in win}
        _extra = [_m for _m in _frozen if target_id(_m) not in _win_ids and _m.get('match_key') not in _win_ids]
        _extra = _extra[:FROZEN_READ_CAP]
        # the frozen reads get their own room in the budget: a full window of live fixtures would otherwise take
        # every page and leave the repair with none (measured 2026-12-17: 45 of 45 pages went to the window).
        targets = order[:max(0, max_pages - len(_extra))] + _extra
        urls = {k: r['source_url'] for k, r in rows.items() if r.get('source_url')}
        pair_urls = {}
        # published urls first; the fixtures page (today's list) is read once, only when a target has no url yet
        # a row read from a page the caller names needs no listing: the listing is what a frozen row has fallen out
        # of, and asking it again is what made "read the frozen row" impossible (2026-12-17).
        if frozen and _frozen:
            for _d, _n in date_listing(fetch, frozen_dates(_frozen), urls, pair_urls):
                print('frozen %s: %s url(s) from that day\'s own listing' % (_d, _n))
            # the days' listings are not reachable at ysscores (405); a team page is, so the rows that still have no
            # page get one GET per team, capped, and the URL it prints is used like any other.
            _team_ids = []
            for _m in _frozen:
                _team_ids += [p[3:] for p in str(_m.get('match_key') or '').split('|') if p.startswith('ys:')]
            for _tid, _n in team_page_urls(fetch, _team_ids, urls, pair_urls, cap=FROZEN_TEAM_CAP):
                print('frozen team %s: %s url(s) from its page' % (_tid, _n))
        need_list = any(target_id(m) not in urls and (ys_pair(m) or None) not in pair_urls
                        for m in targets) and not (only and only_url)
        dates = ['fixtures'] if need_list else []
        try:
            if need_list:
                try:
                    page = fetch(LIST_URL)
                    for k, v in list_page(page).items():
                        urls.setdefault(k, v)
                    for _pk, _pv in list_page_pairs(page).items():
                        pair_urls.setdefault(_pk, _pv)
                except Skip as e:
                    skipped.append(str(e))
            budget = max_pages - len(dates)
            _nourl = [m for m in targets if not (urls.get(target_id(m)) or pair_urls.get(ys_pair(m))
                                                 or (rows.get(target_id(m)) or {}).get('source_url'))]
            print('read targets: %d (%d frozen), %d with no page url' % (len(targets), len(_extra), len(_nourl)))
            for m in targets:
                if fetched >= budget:
                    break
                mid = target_id(m)
                # a row that was read before carries the page it was read from; that is the only URL a frozen row
                # is likely to have, and asking a listing for it is what made the frozen read yield nothing.
                if m.get('match_key') in _frozen_keys:
                    # a frozen row is keyed on two team ids, so the page is found by the pair its own key carries:
                    # urls.get(mid) would be the team id's page, which is a different fixture.
                    url = (pair_urls.get(ys_pair(m)) or urls.get(mid) or ((rows.get(mid) or {}).get('source_url')))
                else:
                    url = ((only_url if (only and only_url) else None) or urls.get(mid) or pair_urls.get(ys_pair(m))
                           or ((rows.get(mid) or {}).get('source_url')))
                if not url:
                    continue   # the list page did not print it: no guessed URL
                sleep(pause)
                try:
                    h = fetch(url)
                except Skip as e:
                    skipped.append(str(e))
                    fetched += 1
                    continue
                fetched += 1
                p = parse(h, match_id_of(url, mid))
                start = parse_iso(p.get('start_utc')) or parse_iso(m.get('kickoff_utc'))
                r = rows[mid]
                # the page's own kickoff against the row's, before the status is read off it: a fixture the source
                # moved is re-keyed here, and a move of POSTPONED_SHIFT_H hours or more is published as a
                # postponement with the old time kept beside it (see kickoff_moved above).
                _moved = kickoff_moved(r, p.get('start_utc'), now)
                if _moved:
                    _moved_from_keys.add(r.get('match_key'))
                st = status_of(p, start, now)
                # Owner 2026-12-08 (parent): `minute` is a number field and the app reads it as one; the printed
                # text goes beside it in minute_text, the same rule live_ticks follows. A live row used to publish
                # «الشوط الأول» inside `minute`, which is text where a number belongs.
                _mt = (p['status_text'] or None) if st == 'live' else None
                r.update(status=st, minute=tick_minute(_mt), minute_text=_mt,
                         score_home=to_int(p['score_home']), score_away=to_int(p['score_away']),
                         stadium_ar=p['stadium_ar'] or r.get('stadium_ar'), referee_ar=p['referee_ar'] or r.get('referee_ar'),
                         state='single_source_ys', source_url=url, read_at_utc=iso(dt.datetime.now(dt.timezone.utc)))
                # the page url is the proof of the id: /match/<id>/ IS the match id. The feed's number is kept
                # only when it is not one of this fixture's own team ids, and the field stays empty when neither
                # the feed nor the url carries an id (live_match_id).
                if _moved:
                    _from, _to, _hours = _moved
                    r['kickoff_moved_from'] = _from
                    r['kickoff_moved_at_utc'] = iso(dt.datetime.now(dt.timezone.utc))
                    r['kickoff_source'] = url
                    r['kickoff_utc'] = _to
                    r['date'] = _to[:10]
                    _k, _shape = row_key(_to[:10], _to, r.get('home_id'), r.get('away_id'), r.get('match_key'))
                    r['match_key'] = _k
                    r['match_key_shape'] = _shape
                    r['canon'] = row_canon({'kickoff_utc': _to}, r.get('home_id'), r.get('away_id'))
                    if abs(_hours) >= POSTPONED_SHIFT_H:
                        # the clock says the old time has passed and the source says the fixture has not: that is a
                        # postponement, and it is written as one instead of leaving the row `scheduled` for ever.
                        r['status'] = 'postponed'
                        r['minute'] = None
                        r['minute_text'] = None
                        r['status_note'] = ('the source moved this kickoff from %s to %s (%+.1f h): the fixture was '
                                            'not played at the announced time' % (_from, _to, _hours))
                r['ys_match_id'] = live_match_id(r.get('ys_match_id'), r.get('match_key'), url)
                name_the_s365_id.stamp([r], default_source='live_match_id')
        except Stop as e:
            stopped = str(e)
    score_retries = reread_null_scores(rows, fetch, sleep, pause, offline=offline)
    resolved = R.add_channel_ids(list(rows.values()))
    # Owner 2026-12-08 (parent): this file printed the source spelling while the centre printed the decided one -
    # 68 values on 50 ids differed across 307 joined matches and 65 of them had the centre on the decided name, so
    # the file was being built without reading either table. Order matters: the correction table first, then the
    # one name per id, because team_names writes the field last and would undo a correction applied after it.
    # The names are applied after add_channel_ids, which resolves channel ids from the names as printed.
    _corrected = name_corrections.apply(list(rows.values()))
    _missing_names = []
    _unified = team_names.apply(list(rows.values()), centre=True, missing=_missing_names)
    if _corrected or _unified:
        print('team names from the two tables: corrected %d, unified %d, ids with no decided name %d'
              % (_corrected, _unified, len(_missing_names)))
    # Owner 2026-12-08 (parent): the centre prints a qualified name where two ids share one (الأهلي المصري against
    # الأهلي السعودي). A file that stops at the two tables prints the bare name and the card says two different
    # things for the same club, so the qualifier is applied here too, last, on the name those two decided.
    # Owner 2026-12-08 (parent): a centre that is not there is not a centre with no collisions. `shared_ids([])`
    # returns nothing, the file then reports zero shared names, and a card prints the bare name in this lane and the
    # qualified one in the other - the defect this call exists to stop, reported as a clean result. So the read is
    # guarded and the report says which file it read, or that it read none.
    _centre_path = os.path.join(ROOT, 'match_center.json')
    if os.path.exists(_centre_path):
        _centre_rows = (load(_centre_path) or {}).get('matches') or []
        _shared_from = 'match_center.json, %d row(s)' % len(_centre_rows)
    else:
        _centre_rows = []
        _shared_from = ('match_center.json is not beside this file, so the shared-name set was NOT read: no name '
                        'was qualified by a shared name this run, which is not a report that there are none')
        print('REFUSED to report no shared names: %s' % _shared_from)
    _qualified = team_display_names.apply(
        list(rows.values()), shared=team_display_names.shared_ids(_centre_rows))
    _qualified['shared_from'] = _shared_from
    if _qualified['changed'] or _qualified['conflicts']:
        print('team names qualified where two ids share a name: %d written (%d ids, %d still shared)'
              % (_qualified['changed'], _qualified['qualified'], len(_qualified['conflicts'])))
    # one row per fixture. A row can enter `rows` twice - once keyed on its ys id and once on its fixture key - and
    # the file must not print the same fixture twice: the freshest read is the one published, and the count is said
    # out loud rather than dropped quietly.
    _by_key = {}
    _collapsed = 0
    for _r in rows.values():
        _k = _r.get('match_key')
        _prev = _by_key.get(_k)
        if _prev is None:
            _by_key[_k] = _r
            continue
        _collapsed += 1
        if str(_r.get('read_at_utc') or '') > str(_prev.get('read_at_utc') or ''):
            _by_key[_k] = _r
    if _collapsed:
        print('one row per fixture: %d duplicate(s) collapsed' % _collapsed)
    _out_rows = sorted(_by_key.values(), key=lambda r: (r['kickoff_utc'] or '', str(r.get('ys_match_id') or '')))
    if merge_published:
        # Owner 2026-12-08 (parent): a run that reads the public source sees only its own window - today's
        # fixtures - and the shrink guard is right to refuse a rebuild that drops the 250 published rows the run
        # never looked at. So the published rows this run did not touch are carried into the file, and the guard
        # then speaks about what the run actually changed. Nothing is removed, and a row the run did read is the
        # run's version.
        _seen = {r.get('match_key') for r in _out_rows}
        # a carried row is not exempt from the id guard: it is published by this run, so it is published with a
        # value this run can defend. Its own url carries the id where the number it arrived with is a team id.
        # a published file can itself hold the same fixture twice (measured 2026-12-17: النصر x الشباب on 12-12 and
        # الأهلي x الاتفاق on 12-15, each twice, both copied forward by every run since 16 December). The guard has to
        # grow as it carries, or a duplicate is carried as many times as it appears.
        _carried = []
        for _r in (load(lp).get('rows') or []):
            _k = _r.get('match_key')
            if _k in _seen or _k in _moved_from_keys:
                continue
            _seen.add(_k)
            _carried.append(dict(_r, ys_match_id=live_match_id(_r.get('ys_match_id'), _k, _r.get('source_url'))))
        _out_rows += _carried
        _out_rows.sort(key=lambda r: (r['kickoff_utc'] or '', str(r.get('ys_match_id') or '')))
    # a name that arrives with its qualifier takes a second one when team_display_names decides one for the same id:
    # the feed prints الأهلي السعودي and the qualifier table appends السعودي again, so 8 of 379 published rows said
    # الأهلي السعودي السعودي while the centre and the channels file said it once. Measured 2026-12-10: the same 8
    # rows in match_live and match_stats, 0 keys where one file is doubled and the other is not, and match_channels
    # carries the single form for every one of them. The repair runs on the rows this run publishes, carried rows
    # included: a carried row is published by this run, and repairing only the rows the run read would leave the
    # published file doubled until each of them was read again.
    _doubled = 0
    for _r in _out_rows:
        for _side in ('home_ar', 'away_ar'):
            _fixed = repair_doubled_qualifier(_r.get(_side))
            if _fixed != _r.get(_side):
                _r[_side] = _fixed
                _doubled += 1
    if _doubled:
        print('doubled qualifier repaired on %d name(s)' % _doubled)
    # Owner 2026-12-17 (parent 20:08 Cairo): a row whose kickoff is long past and that nothing could read is
    # published as unknown with the reason written, not as scheduled or delayed. This runs on the rows this run
    # publishes, carried rows included - a carried row is published by this run, and the lie is the same either way.
    _unknown_marked = mark_a_frozen_row_unknown(_out_rows, now)
    if _unknown_marked:
        print('frozen rows published as unknown: %d (no_old_date_source)' % _unknown_marked)
    # how long ago each fixture's own time was. Stamped on the carried rows too: this run publishes them.
    for _r in _out_rows:
        _r['kickoff_passed_s'] = kickoff_passed_s(_r.get('kickoff_utc'), now)
    out = dict(
        block='match_live', schema='match_live v1: keyed by match_key and ys_match_id; status not_started|live|finished; minute is a number or null, the source text as printed is in minute_text',
        source='ysscores match pages (one GET per page, 62 s apart, stop on 403/429) joined to match_channels.json',
        rate_limits='one GET per page; at most %d GETs per hourly run; stop on 403/429' % max_pages,
        updated_at=iso(now), stopped=stopped,
        # Pipeline parent 2026-12-11: this file carried no read clock on the fallback path at all, so a run that
        # read the ys pages and found nothing new republished the bytes and left `last_read_utc` where the last
        # worker read left it - 22:58:36Z while the lane kept publishing at 01:58 and 02:31. A run that reads says
        # when it read, whether or not the rows moved; that is a different fact from `updated_at`, which is the
        # content marker, and freshness_gate reads this one for match_live.
        last_read_utc=iso(now),
        team_names_missing=_missing_names,
        team_names_qualified=_qualified,
        team_names_doubled_repaired=_doubled,
        rows=_out_rows)
    # Owner 2026-12-07 (parent): the guard speaks only for a write this run would make. refresh-live passes
    # --skip-match-live because the results agent owns that file, and until this ran after the branch a run that
    # wrote nothing was refused for the file it does not write - which killed the ys_cards work in the same run.
    if not skip_match_live:
        refusal = guard_shrink(len(out['rows']), len(old), allow_shrink,
                               published_stamp=(load(lp).get('updated') if os.path.exists(lp) else None),
                               run=os.environ.get('GITHUB_RUN_ID'))
        if refusal:
            # 2026-12-11 (parent): the refusal goes on the file it protects. A guard that only returns a dict leaves
            # match_live.json frozen with nothing on it to say a build tried, and the served bytes look the same
            # whether the lane is holding a bad rebuild back or has not run for six hours.
            _on_disk = load(lp) if os.path.exists(lp) else {}
            record_refusal(lp, out, nonnull(_on_disk), nonnull(out), why=refusal)
            return dict(window=len(win), fetched=fetched, stopped=stopped, skipped=skipped,
                        refused=refusal, rows=len(out['rows']), published=len(old))
    if skip_match_live:
        print('match_live.json is not written by this run (--skip-match-live): the guard does not apply to it')
    else:
        # owner 2026-12-07: the marker is derived from the content, never hand-set (updated_at=iso(now) below
        # would move it on a no-op run and hide a real change on a rebuild that kept the same rows)
        write_attempt(out, nonnull(out), False, path=lp)
        changed, stamp = save_feed(lp, out, content=content_without_ages)
        print('match_live changed:', changed, '| marker', stamp)
        # Owner 2026-12-08 (parent): the same rows are published as the tick map, because the app reads
        # live_ticks.json and not match_live.json. A skipped run leaves both files alone: its rows are the ones
        # already published, and a fresh generated_utc over old state would read as a live file that is not one.
        # the tick rows are the same rows minus the age: live_ticks is re-served every few seconds and a field
        # that ticks would make every poll look like a content change.
        print('live_ticks rows touched:', write_ticks(
            [{k: v for k, v in r.items() if k != 'kickoff_passed_s'} for r in out['rows']],
            now, read_error=read_error))
    # 2026-12-13 (parent 20:42Z): ys_cards.json has no reader in the app - measured on the release branch, the
    # name appears only in doc comments in Published.kt, never as a load() or a URL - and the worker hides it by
    # decision (__LV_HIDDEN). This lane kept writing it every cycle, so a file nobody could read was produced
    # every hour and a guard failed on it every run. A file with a writer and no reader is a defect; the writer
    # goes, the file is deleted from the repo, and the name stays hidden. The undo is this block, the file and
    # the name in __LV_HIDDEN, together.
    return dict(window=len(win), fetched=fetched, stopped=stopped, skipped=skipped,
                score_retries=score_retries)


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--max-pages', type=int, default=40)
    ap.add_argument('--pause', type=float, default=62.0)
    ap.add_argument('--now')
    ap.add_argument('--read-error', default=None,
                    help='why the lane could not be read this run; carried into live_ticks.json')
    ap.add_argument('--offline', action='store_true')
    ap.add_argument('--skip-match-live', action='store_true')
    ap.add_argument('--merge-published', action='store_true',
                    help='carry the published rows this run did not read into the file (a window-only run)')
    ap.add_argument('--frozen', action='store_true',
                    help='read the published rows that left the read window with no final state: one listing per '
                         'day they sit on, then one page per row (the path for a row that would otherwise never be '
                         'read again)')
    ap.add_argument('--url', default=None, metavar='URL',
                    help='the page to read for --match, when the listing does not print it (a frozen row)')
    ap.add_argument('--match', default=None, metavar='KEY',
                    help='re-read exactly this fixture (match_key or ys_match_id) even outside the read window; '
                         'carries the other published rows, so a single-row read is not a rebuild')
    ap.add_argument('--allow-shrink', action='store_true',
                    help='publish even when the rebuild loses a large share of the published rows')
    a = ap.parse_args()
    now = parse_iso(a.now) if a.now else dt.datetime.now(dt.timezone.utc)
    _merge = a.merge_published
    if a.frozen:
        # a frozen read touches a handful of rows and must not be published as a rebuild of the file
        _merge = True
    if a.match and not _merge:
        # one row is not a rebuild: without the carry, the run would publish one row over the published 280 and the
        # shrink guard would refuse it - correctly. The carry is what makes this an update instead of a replacement.
        print('--match: carrying the published rows this run does not read')
        _merge = True
    res = run(now, a.max_pages, a.pause, a.offline, skip_match_live=a.skip_match_live, allow_shrink=a.allow_shrink,
                read_error=a.read_error,
              merge_published=_merge, only=a.match, only_url=a.url, frozen=a.frozen)
    print(json.dumps(res, ensure_ascii=False))
    if res.get('refused'):
        print('::error::' + res['refused'], file=sys.stderr)
        sys.exit(1)
