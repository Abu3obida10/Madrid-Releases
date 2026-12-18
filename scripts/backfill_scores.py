#!/usr/bin/env python3
"""Fill the score of a finished fixture that was never scored.

Why this exists (parent 2026-12-07 02:59): the published centre carries 342 past fixtures and 100 of them
have no score. 34 of those sit in 11 competitions where no past fixture has a score at all - a source
coverage question, not a defect here. The other 66 sit in competitions whose sibling fixtures do have
scores, and the cause is structural: nothing in this repo re-reads a finished match's score once it has
left the live window. A score arrives from the live lane, from a correction, or from the filgoal/ysscores
read that happens around kickoff, so a fixture added to the list after its matchday never gets one.

What it does: reads the published centre, selects the past fixtures with no score, groups them by
competition so a competition with no coverage is told apart from a genuine gap, reads the score from the
sources this repo already reads, and writes data/score_backfill.json. scripts/build_match_center.py is the
only writer of match_center.json and consumes that file (load_score_backfill / apply_score_backfill).

Where a score may come from - and every one of them keeps its page URL and read time:
  filgoal match page    the page id the repo already recorded for that fixture (data/filgoal_match_pages.json)
  ysscores match page   the match id match_stats.json already resolved for that fixture
  365scores day listing the listing the live lane is built from (langId=27, Arabic names), one request per
                        Cairo date, matched by the ys->365 crosswalk pair when it exists, else by both team
                        names at that kickoff

What it will not do:
  * overwrite a score a row already carries;
  * fill a postponed, cancelled or abandoned fixture;
  * write a score with no page URL and read time behind it;
  * write a score two sources disagree on - that row stays open with both values in the report;
  * guess a fixture onto a page: a page is attached on the fixture's own page id, or on both team names at
    that kickoff, or on the crosswalk pair, and nothing else.

Usage: backfill_scores.py [--centre URL|FILE] [--out FILE] [--report FILE] [--max-pages N] [--refresh]
                          [--now ISO]
Exit 0 always when the centre was readable; 2 when it was not (nothing written).
"""
import argparse
import datetime as dt
import difflib
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.request

import fixture_match
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ar_text as ar  # noqa: E402  the one Arabic fold
from net_url import quote_url  # a url that carries text is quoted before it reaches the network

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.environ.get('MR_ROOT') or os.path.dirname(HERE)
CENTRE_URL = 'https://madrid-live.mostafahassan1582000.workers.dev/v1/file/match_center.json'
CENTRE_FILE = os.path.join(ROOT, 'match_center.json')
FG_PAGES = os.path.join(ROOT, 'data', 'filgoal_match_pages.json')
STATS = os.path.join(ROOT, 'match_stats.json')
CROSSWALK = os.path.join(ROOT, 'ys_365_crosswalk.json')
OUT = os.path.join(ROOT, 'data', 'score_backfill.json')
CACHE = os.path.join(ROOT, '.score_cache')

UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36'
DELAY = 1.5                 # one GET per page, polite spacing. Measured 2026-12-08 on ysscores: six threads
                            # got 37 refusals (HTTP 429) out of 60 pages, and the same 37 pages read cleanly one at
                            # a time with 1.4 s between requests, 37 of 37. Do not make this concurrent, and do not
                            # drop it back to 0.6 to save a minute: the 429s cost more than the minute.
MAX_PAGES = 120             # per run; a backfill is not urgent enough to hammer a source
KICK_WINDOW_MIN = 45        # a 365 listing row is only a candidate this close to our kickoff
NAME_MIN = 0.85             # both team names must score at least this against the listing's names
NAME_MARGIN = 0.08          # and beat the runner-up by this much, or the fixture is ambiguous
SIDE_MIN = 0.80             # a page's two names must match ours one way round at least this well
COMP_MIN = 0.65             # a name-matched game must play in a competition whose name resembles ours
C365 = ('appTypeId=5&langId=27&timezoneName=Africa/Cairo&userCountryId=21&sports=1')
ALLSCORES = 'https://webws.365scores.com/web/games/allscores/?' + C365 + '&startDate=%s&endDate=%s'
YS_MATCH = 'https://www.ysscores.com/ar/match/%s/x'
FG_MATCH = 'https://www.filgoal.com/matches/%s'

VOID_STATUSES = ('postponed', 'cancelled', 'canceled', 'abandoned', 'suspended')
VOID_WORDS = ('postponed', 'postponement', 'cancelled', 'canceled', 'abandoned', 'suspended',
              'مؤجل', 'مؤجلة', 'تأجيل', 'تأجلت', 'تم التأجيل', 'ملغاة', 'ملغي', 'ألغيت', 'إلغاء', 'الغيت',
              'متوقّف', 'متوقف', 'توقف', 'تركت')
ENDED_WORDS = ('ended', 'full time', 'after extra time', 'after penalties',
               'انتهت', 'انتهى', 'نهاية المباراة', 'بعد التمديد', 'بعد الوقت الإضافي', 'بعد ركلات الترجيح',
               'ركلات الترجيح', 'فوز تقني')


def now_utc():
    return dt.datetime.now(dt.timezone.utc)


def carry_the_skipped_rows_that_stopped_being_skipped(out_path, skipped, filled, now):
    """A row that was skipped and is no longer skipped stays in the file, with what happened to it.

    Owner 2026-12-18 (parent 11:13 EET). `skipped_rows` was this run's list and nothing else, so a row skipped
    yesterday and filled today simply disappeared - and the content guard refused the centre's push with
    `data/score_backfill.json (rows:skipped_rows): missing_rows 1, undeclared match_key=2026-12-18|17:30|ys:205686|ys:205687`,
    because that fixture has not kicked off yet, so the window could not prove it was over. The row had not been
    lost; it had stopped being a question, and the file had no way to say so.

    A previous row that is not in this run's list is carried: `state: filled` with the score it got when this run
    filled it, or `state: no_longer_open` with the time it was last seen. A row whose kickoff is more than 48 hours
    behind is not carried - its fixture is over, and that is the one thing the guard's window lets leave.
    """
    try:
        with open(out_path, encoding='utf-8') as fh:
            previous = (json.load(fh) or {}).get('skipped_rows') or []
    except (OSError, ValueError):
        previous = []
    here = {r.get('match_key') for r in skipped}
    carried = []
    for row in previous:
        key = (row or {}).get('match_key')
        if not key or key in here:
            continue
        ko = parse_iso(row.get('kickoff_utc'))
        now_aware = now if now.tzinfo is not None else now.replace(tzinfo=dt.timezone.utc)
        if ko is not None and (now_aware - ko).total_seconds() / 60.0 > 48 * 60:
            continue
        kept = dict(row)
        if key in filled:
            kept['state'] = 'filled'
            kept['filled_at'] = iso(now)
            score = (filled[key] or {}).get('score') or {}
            kept['score'] = {k: score.get(k) for k in ('home', 'away')}
        else:
            kept['state'] = 'no_longer_open'
            kept['last_seen_at'] = iso(now)
        carried.append(kept)
    return skipped + carried


def iso(t):
    return t.strftime('%Y-%m-%dT%H:%M:%SZ')


def parse_iso(s):
    if not s:
        return None
    try:
        return dt.datetime.fromisoformat(str(s).replace('Z', '+00:00')).astimezone(dt.timezone.utc)
    except ValueError:
        return None


# ------------------------------------------------------------------ names
def norm_name(s):
    return ar.fold(s, letters=ar.LETTERS_WIDE, lower='after')


def name_sim(a, b):
    """How much two names are the same string. A source spells a club its own way; the kickoff decides the
    rest, so this only has to separate two clubs playing at the same minute."""
    na, nb = norm_name(a), norm_name(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    if na in nb or nb in na:
        return 0.93
    return difflib.SequenceMatcher(None, na, nb).ratio()


STOPWORDS = ('ال', 'نادي', 'فريق', 'كلوب', 'اف', 'سي', 'fc', 'club', 'sc')


def name_tokens(s):
    t = unicodedata.normalize('NFKC', str(s or '')).lower()
    t = re.sub(r'[\u064b-\u0652\u0640]', '', t)
    t = re.sub(r'[أإآ]', 'ا', t).replace('ى', 'ي').replace('ة', 'ه')
    out = []
    for w in re.split(r'[^\w]+', t):
        if len(w) > 1 and w not in STOPWORDS:
            out.append(w)
    return out


def token_sim(a, b):
    """The share of the shorter name's words that the other name carries, either way round.

    'نجم المتلوي' against 'النجم الرياضي بالمتلوي', or 'جل فيسنتي' against 'جيل فيسنتي بارسيلوش', are the
    same club spelled at different lengths - a character ratio cannot see that, the words can.
    """
    ta, tb = name_tokens(a), name_tokens(b)
    if not ta or not tb:
        return 0.0
    short, long_ = (ta, tb) if len(ta) <= len(tb) else (tb, ta)
    hit = sum(1 for t in short
              if any(t in x or x in t or difflib.SequenceMatcher(None, t, x).ratio() >= 0.75 for x in long_))
    return hit / float(len(short))


def team_sim(a, b):
    """A club name score that ranks an exact or contained name above word agreement, and word agreement above
    a loose character ratio."""
    return max(name_sim(a, b), 0.92 * token_sim(a, b))


def script_of(s):
    """arabic | latin | other - two names in different scripts cannot be compared as strings."""
    t = str(s or '')
    if re.search(r'[\u0600-\u06ff]', t):
        return 'arabic'
    if re.search(r'[A-Za-z]', t):
        return 'latin'
    return 'other'


COMPETITION_ALIASES = os.path.join(ROOT, 'data', 'competition_aliases.json')
_ALIASES = {}


def competition_aliases(path=None):
    """The pairs of competition labels that were read in a listing and found to be one competition.

    Owner 2026-12-09 02:18 Cairo (parent): the centre names the English second tier دوري الدرجة الأولى الإنجليزي
    and 365 calls it تشامبيونشيب. No string comparison bridges that, and comparing the two names as if one of them
    must be wrong cost 57 fixtures their match in one cycle.
    """
    p = path or COMPETITION_ALIASES
    if p in _ALIASES:
        return _ALIASES[p]
    try:
        with open(p, encoding='utf-8') as f:
            doc = json.load(f)
    except (OSError, ValueError):
        doc = {}
    pairs = set()
    for r in doc.get('pairs') or []:
        ours, theirs = str(r.get('ours') or '').strip(), str(r.get('theirs') or '').strip()
        if ours and theirs:
            pairs.add((ours, theirs))
            pairs.add((theirs, ours))
    _ALIASES[p] = pairs
    return pairs


def competition_agrees(ours, theirs):
    """(ok, note). A competition name is a second check on a name-matched game, but only when both names are
    in one script: the centre carries a few competitions in Latin ('CAF Confederation Cup') that 365 names in
    Arabic, and that is a naming difference, not a contradiction.

    Owner 2026-12-09 02:18 Cairo (parent): a pair read in a listing is one competition under two names, and the
    reading beats the string score. The verdict is recorded on the row either way - it is not a veto.
    """
    if (str(ours or '').strip(), str(theirs or '').strip()) in competition_aliases():
        return True, 'competition alias (both labels were read in the listing)'
    if script_of(ours) != script_of(theirs) or script_of(ours) == 'other':
        return True, 'competition unverified (names in different scripts)'
    s = team_sim(ours, theirs)
    return (s >= COMP_MIN), 'competition %.2f' % s


def words_in(text, words):
    t = str(text or '').strip().lower()
    return any(w in t for w in words)


def void_state(*texts):
    for t in texts:
        if words_in(t, VOID_WORDS):
            for w in ('ملغاة', 'ملغي', 'ألغيت', 'إلغاء', 'cancel', 'abandon', 'suspend'):
                if w in str(t).lower():
                    return 'cancelled'
            return 'postponed'
    return None


# ------------------------------------------------------------------ fetching
class FetchFailed(Exception):
    """A page that could not be read. Cached, so a re-run does not ask for the same 404 again."""

    def __init__(self, code, url):
        super().__init__('%s %s' % (code, url))
        self.code = code
        self.url = url


def fetch(url, key, refresh=False):
    """`(body, read_at)` - the bytes, and the moment they came off the network.

    `read_at` is None when the body came from the local page cache. A cached page was read at some earlier moment
    this function cannot name, so a caller may not borrow the moment it was replayed: the cache is not a read.

    2026-12-10: `read_at_utc` was stamped when the body was parsed, so two reads that happened in different
    moments carried the same time and a cache replay carried a read time it never earned - a field named "read at"
    that recorded "parsed at". The read time is taken here, where the network call returns, and nowhere else.
    """
    os.makedirs(CACHE, exist_ok=True)
    p = os.path.join(CACHE, key)
    err = p + '.err'
    if not refresh:
        if os.path.exists(p):
            with open(p, encoding='utf-8') as f:
                return f.read(), None
        if os.path.exists(err):
            with open(err, encoding='utf-8') as f:
                raise FetchFailed(int((f.read() or '0').strip() or 0), url)
    req = urllib.request.Request(quote_url(url), headers={'User-Agent': UA, 'Accept-Language': 'ar,en;q=0.8'})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            body = r.read().decode('utf-8', 'ignore')
    except urllib.error.HTTPError as e:
        # a failed fetch has no read time: the field is not written at all
        with open(err, 'w', encoding='utf-8') as f:
            f.write(str(e.code))
        raise FetchFailed(e.code, url)
    read_at = iso(now_utc())
    with open(p, 'w', encoding='utf-8') as f:
        f.write(body)
    time.sleep(DELAY)
    return body, read_at


def fetch_json(url, key, refresh=False):
    body, read_at = fetch(url, key, refresh)
    return json.loads(body), read_at


def get(url, key, refresh=False):
    """The body alone, for the callers that record no read time (`build_expected_lineups`, `lineup_post_whistle`).

    They keep the signature they had. A caller that needs the moment of the read calls `fetch` instead; the cache
    rule is the same for both, and the wrapper cannot hand out a moment it does not have.
    """
    return fetch(url, key, refresh)[0]


def get_json(url, key, refresh=False):
    return fetch_json(url, key, refresh)[0]


def stamp_read(read, read_at, from_listing=False):
    """Put the read time on a read, or say it was a cache replay. Never invent a moment.

    A page served from `.score_cache` was not read now. It carries `cache_hit` and the moment it was replayed,
    and no `read_at_utc` - the two moments are different facts and must not share one field.
    """
    if read_at:
        read['read_at_utc'] = read_at
        if from_listing:
            read['read_from'] = 'day_listing'
    else:
        read['cache_hit'] = True
        read['served_from_cache_at'] = iso(now_utc())
    return read


# ------------------------------------------------------------------ reading a page
def strip_tags(s):
    return re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', s or '')).strip()


def as_goals(v):
    """A goal count, or None. The sources print -1 for 'no score' and that is not a number of goals."""
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return v if v >= 0 else None
    if isinstance(v, float):
        return int(v) if v >= 0 and v == int(v) else None
    s = str(v if v is not None else '').strip()
    if not s:
        return None
    try:
        n = int(s)
    except ValueError:
        return None
    return n if n >= 0 else None


def parse_filgoal(body, fid, read_at=None):
    """The two score blocks, the status span and the two team names the page prints beside them.

    filgoal prints the goals inside <b class=home-score>, and the names in the two team blocks (div.f /
    div.s), which is what lets a page be read the right way round when it lists the fixture the other way.
    """
    out = {'source': 'filgoal', 'url': FG_MATCH % fid, 'names': [None, None]}
    for side in ('home', 'away'):
        m = re.search(r'<b class="%s-score"[^>]*>(.*?)</b>' % side, body, re.S)
        out['home' if side == 'home' else 'away'] = as_goals(strip_tags(m.group(1))) if m else None
        blk = re.search(r'<div class="%s">(.*?)</div>' % ('f' if side == 'home' else 's'), body, re.S)
        if blk:
            n = re.search(r'<strong>(.*?)</strong>', blk.group(1), re.S)
            out['names'][0 if side == 'home' else 1] = strip_tags(n.group(1)) if n else None
    st = re.search(r'<span class="status[^"]*"[^>]*>(.*?)</span>', body, re.S)
    out['status_text'] = strip_tags(st.group(1)) if st else None
    out['goals'] = goals_of_filgoal(body)
    if out['goals'] and any(g.get('side') is None for g in out['goals']):
        # a goal the page cannot place on a side is not a list to publish
        out['goals'] = None
        out['goals_note'] = 'the page states goals but its team ids do not resolve them to a side'
    return stamp_read(out, read_at)


YS_GOAL_STATUS = {'1': 'normal', '4': 'own', '5': 'penalty'}


def goals_of_ys(body):
    """Every goal the page states, as the page states it, or None when the page has no event markup at all.

    The page renders each event as a tag carrying event_id, status, min, player_a, an Arabic event_name and a
    class that says which side it belongs to (team-a is home, team-b is away). The page prints each event twice
    - in the running timeline and in the summary block - with the same event_id, so the events are keyed by
    that id.

    Measured 2026-12-08 on 35 pages / 586 events: status 1 is "هدف" (a goal), 4 is "هدف في مرماه" (an own goal)
    and 5 is "ضربة جزاء" (a penalty, and the event that carries the goal), so all three are goals. 6 is "ضربة
    جزاء ضائعة" (a penalty missed), 7 is "هدف ملغي" (a disallowed goal), 22 is "في العارضة" (off the woodwork),
    2 and 3 are the cards and 8 is a substitution; none of those is a goal. 21 is "فرصة ضائعة" (a chance
    missed), seen once in 586 events, and it is not a goal either, so any status outside 1, 4 and 5 is left out
    of the count. Counting 1 + 4 + 5 per side equals the page title's score on 14 of 14 pages, both sides, and
    it turned 20 of 21 previously short lists into exact ones. An own goal counts for the side the tag names,
    which is the side that benefits from it.

    2026-12-08 (parent): a list that does not add up to the score is worse than no list, because it reads as
    fact. So this returns the list and lets the caller decide; the caller only writes it when the count equals
    the score it already has.
    """
    tags = re.findall(r'<[^<>]*event_id="[^"]*"[^<>]*>', body)
    if not tags:
        return None
    seen = {}
    for t in tags:
        a = dict(re.findall(r'([\w:-]+)="([^"]*)"', t))
        seen.setdefault(a.get('event_id'), a)
    out = []
    for a in seen.values():
        kind = YS_GOAL_STATUS.get(a.get('status'))
        if not kind:
            continue
        try:
            minute = int(a.get('min') or 0)
        except ValueError:
            minute = 0
        out.append({'minute': minute, 'player': a.get('player_a'),
                    'side': 'home' if 'team-a' in (a.get('class') or '') else 'away', 'type': kind})
    out.sort(key=lambda g: g['minute'])
    return out


def disallowed_of_ys(body):
    """Every goal the page says was cancelled, kept apart from the goals because it is not one.

    2026-12-08 (parent): status 7 is "هدف ملغي" - a goal that was disallowed. It does not count towards the
    score and it must not sit in the goal list, but the screen wants to draw it, so it is carried on its own
    field instead of being dropped. Returns None when the page has no event markup at all.
    """
    tags = re.findall(r'<[^<>]*event_id="[^"]*"[^<>]*>', body)
    if not tags:
        return None
    seen = {}
    for t in tags:
        a = dict(re.findall(r'([\w:-]+)="([^"]*)"', t))
        seen.setdefault(a.get('event_id'), a)
    out = []
    for a in seen.values():
        if a.get('status') != '7':
            continue
        try:
            minute = int(a.get('min') or 0)
        except ValueError:
            minute = 0
        out.append({'minute': minute, 'player': a.get('player_a'),
                    'side': 'home' if 'team-a' in (a.get('class') or '') else 'away', 'type': 'disallowed'})
    out.sort(key=lambda g: g['minute'])
    return out


def _field(body, name):
    """One numeric field out of the page's own JSON, or None."""
    m = re.search(r'"%s":\s*(-?\d+)' % re.escape(name), body)
    return m.group(1) if m else None


def goals_of_filgoal(body):
    """Every goal the filgoal page states, out of the page's own Events array.

    2026-12-08: the page carries {"Events":[{"MatchEventTypeId":1,"MatchEventTypeName":"هدف","TeamId":1,
    "PlayerAName":"...","CalculatedTime":53}, ...]}. Type 1 is a goal and 8 is a penalty scored, so both are
    goals; 3 is a yellow card. TeamId is the page's own side id, resolved against the page's HomeTeamId and
    AwayTeamId, so no name matching happens here.

    Measured on the 16 blank rows whose only recorded page is filgoal: 5 carried a list that adds up to the
    score, 9 carried an empty Events array on a match that has a score, and 2 carried events that did not add
    up. So an empty Events array is not a goalless match, and the caller's length check is what decides.

    Returns None when the page has no Events block at all, so 'never read' and 'read and empty' stay distinct.
    """
    i = body.find('"Events":[')
    if i < 0:
        return None
    seg = body[i + len('"Events":'):]
    depth = 0
    end = None
    for k, ch in enumerate(seg):
        if ch == '[':
            depth += 1
        elif ch == ']':
            depth -= 1
            if depth == 0:
                end = k + 1
                break
    if end is None:
        return None
    try:
        arr = json.loads(seg[:end])
    except ValueError:
        return None
    home_id = as_goals(_field(body, 'HomeTeamId'))
    away_id = as_goals(_field(body, 'AwayTeamId'))
    out = []
    for e in arr:
        t = e.get('MatchEventTypeId')
        if t not in (1, 8):
            continue
        tid = as_goals(e.get('TeamId'))
        side = None
        if tid is not None and home_id is not None and away_id is not None:
            side = 'home' if tid == home_id else ('away' if tid == away_id else None)
        out.append({'minute': as_goals(e.get('CalculatedTime')) or as_goals(e.get('Time')) or 0,
                    'player': e.get('PlayerAName'), 'side': side,
                    'type': 'penalty' if t == 8 else 'normal'})
    out.sort(key=lambda g: g['minute'])
    return out


def goals_block(goals, home, away, url, read_at, disallowed=None):
    """The goals fields for one backfilled row: a list only when it adds up, an incomplete marker otherwise.

    2026-12-08 (parent): 'the page gives fewer goals than the score' is not a list to publish. A 2-2 that prints
    three goals on the screen is worse than an empty list, because the empty list says the goals are not known
    and the short list claims to be the match. So the list is written only when its length equals the score, and
    every other case is recorded as incomplete with both numbers and the page it came from.
    """
    out = {}
    if disallowed:
        out['goals_disallowed'] = disallowed
    if goals is None:
        return out
    if len(goals) == home + away:
        out.update({'goals': goals, 'goals_state': 'complete', 'goals_url': url, 'goals_read_at_utc': read_at})
        return out
    out.update({'goals_state': 'incomplete',
                'goals_incomplete': {'expected': home + away, 'found': len(goals), 'url': url,
                                     'read_at_utc': read_at}})
    return out


def parse_ysscores(body, mid, read_at=None):
    """The ysscores match page.

    The page's own title is the one place that carries both team names and the result together:
    'نتيجة مباراة <home> و<away> 2-1 | <competition>'. The id-keyed score elements live_job.py reads are not
    on these pages any more (0 of 65 pages read on 2026-12-07 carried one), so the title is read first and the
    id-keyed elements stay as the fallback.
    """
    out = {'source': 'ysscores', 'url': YS_MATCH % mid, 'names': [None, None]}
    t = re.search(r'<title>(.*?)</title>', body, re.S)
    title = strip_tags(t.group(1)) if t else ''
    m = re.search(r'نتيجة مباراة\s+(.+?)\s+و\s*(.+?)\s+(\d+)\s*-\s*(\d+)', title)
    if m:
        out['names'] = [m.group(1).strip(), m.group(2).strip()]
        out['home'], out['away'] = int(m.group(3)), int(m.group(4))
        out['status_text'] = title
        out['ended_hint'] = True
    else:
        for side in ('home', 'away'):
            mm = re.search(r'id="%s-score-%s"[^>]*>(\d+)<' % (side, mid), body)
            out[side] = as_goals(mm.group(1)) if mm else None
        st = re.search(r'id="between-time-%s"[^>]*>(.*?)</span>' % mid, body, re.S) or \
            re.search(r'id="match-detail-status-end-%s"[^>]*>(.*?)</span>' % mid, body, re.S)
        out['status_text'] = strip_tags(st.group(1)) if st else None
    if 'مباشر' in title or 'لم تبدأ' in title:
        out['live_hint'] = True
    out['goals'] = goals_of_ys(body)
    out['disallowed'] = disallowed_of_ys(body)
    return stamp_read(out, read_at)


def parse_365(g, read_at=None):
    """One game row out of the day listing. statusGroup 4 is the listing's own 'ended'."""
    h = g.get('homeCompetitor') or {}
    a = g.get('awayCompetitor') or {}
    # the read time belongs to the day listing this game came out of, not to the game: one request served every
    # fixture of that date, so the moment is shared on purpose and `read_from` says why it is shared.
    return stamp_read({'source': '365scores',
                       'url': 'https://webws.365scores.com/web/game/?gameId=%s' % g.get('id'),
                       'home': as_goals(h.get('score')),
                       'away': as_goals(a.get('score')),
                       'status_text': g.get('statusText'),
                       'status_group': g.get('statusGroup'),
                       'game_id': g.get('id'),
                       'names': [h.get('name'), a.get('name')],
                       'competition': g.get('competitionDisplayName'),
                       'start_utc': g.get('startTime')}, read_at, from_listing=True)


def read_status(read):
    """ended | postponed | cancelled | live | not_started | unknown - what the source says the state is."""
    v = void_state(read.get('status_text'))
    if v:
        return v
    if read.get('live_hint'):
        return 'live'
    if read.get('ended_hint'):
        return 'ended'
    if words_in(read.get('status_text'), ENDED_WORDS):
        return 'ended'
    if read.get('source') == '365scores' and read.get('status_group') == 4:
        return 'ended'
    if read.get('source') == '365scores' and read.get('status_group') == 3:
        return 'live'
    return 'unknown'


def score_pair(read):
    h, a = as_goals(read.get('home')), as_goals(read.get('away'))
    if h is None or a is None:
        return None
    return (h, a)


def orient(read, row):
    """Put a source's goal counts on our sides, or say the page is not this fixture.

    A page can print the fixture the other way round: filgoal listed كربلاء - غاز الشمال with 0-1 for a row
    whose home side is غاز الشمال, so the result agreed with 365scores (غاز الشمال 1-0) and a naive side-by-side
    comparison called it a disagreement. The two team names decide which way round a page is, and a page whose
    names match neither way is not this fixture and is thrown away.
    """
    names = read.get('names') or [None, None]
    pair = score_pair(read)
    if pair is None:
        return dict(read, side_order=None), 'no score on the page'
    if not names[0] and not names[1]:
        return dict(read, side_order=None), 'page carries no team names'
    straight = min(team_sim(row.get('home_ar'), names[0]), team_sim(row.get('away_ar'), names[1]))
    crossed = min(team_sim(row.get('home_ar'), names[1]), team_sim(row.get('away_ar'), names[0]))
    if max(straight, crossed) < SIDE_MIN:
        return None, 'page teams do not match this fixture (%.2f straight / %.2f crossed)' % (straight, crossed)
    if crossed > straight:
        out = dict(read)
        out['home'], out['away'] = pair[1], pair[0]
        out['side_order'] = 'flipped'
        return out, 'the page prints the fixture the other way round'
    return dict(read, side_order='straight'), 'straight'


# ------------------------------------------------------------------ selecting what to read
def kickoff(row):
    return parse_iso(row.get('kickoff_utc'))


def has_score(row):
    s = row.get('score') if isinstance(row.get('score'), dict) else {}
    return isinstance(s.get('home'), int) and isinstance(s.get('away'), int) and \
        not isinstance(s.get('home'), bool) and not isinstance(s.get('away'), bool)


def is_provisional_score(row):
    """A score the live lane wrote while the match was still being played, with no page behind it.

    Owner 2026-12-17 (parent 19:39 Cairo): USA x Jamaica was published `finished 0-0` and the source carries 4-0.
    The row's score was written by the live lane at 20:53:41Z - twenty-three minutes after the kickoff - and it
    named no source (`live-lane/unstated`). Nothing ever read it again: this module skips a row that already carries
    a score, and the builder never overwrites one, so a number read mid-match was final for ever.

    Provisional means: the live lane wrote it and no page proves it (`score.source` starts with `live-lane/` and
    there is no `verified_url`). A score a page proved is never provisional, whatever its source, and is never
    re-read by this lane.
    """
    s = row.get('score') if isinstance(row.get('score'), dict) else {}
    if not has_score(row):
        return False
    if s.get('verified_url'):
        return False
    return str(s.get('source') or '').startswith('live-lane/')


# One counter over four different facts is a number about the tool, not about the work: a fixture skipped because
# it already carries a score is finished, one skipped because its kickoff is in the future is not due, and one with
# no kickoff cannot be read at all. They are counted apart, and each skipped row keeps its own sentence and code.
def _tally(entries, field):
    """{code: count} over one field of a list of rows - one entry may carry a code or a list of codes."""
    out = {}
    for e in entries or []:
        v = e.get(field)
        for code in (v if isinstance(v, list) else [v]):
            if code:
                out[code] = out.get(code, 0) + 1
    return dict(sorted(out.items()))


SKIP_CODES = {
    'already_has_a_score': 'the row already carries a score: nothing to fill',
    'not_yet_played': 'the kickoff is still in the future: nothing to read yet',
    'no_kickoff': 'the row carries no kickoff time, so it cannot enter a window',
    'void': 'the fixture is postponed, cancelled or abandoned',
}


def _iso(k):
    """The kickoff this row was skipped on, written on the row.

    Owner 2026-12-16 20:25 (parent): a skipped row left `skipped_rows` when its kickoff passed, and the content
    guard refused the push because the row could not prove it left - `live_window.kickoff_age_min` reads
    `kickoff_utc`, and the row did not carry it. A row that says when its own match starts can prove it left.
    """
    if k is None:
        return None
    return k.astimezone(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ') if hasattr(k, 'astimezone') \
        else str(k)


def select(rows, now):
    """(candidates, skipped). A candidate is a fixture that has kicked off, carries no score, and is not a
    void fixture. Everything else is skipped with the sentence it was skipped for and a code that counts it."""
    cands, skipped = [], []
    for r in rows:
        k = kickoff(r)
        if not k:
            skipped.append({'match_key': r.get('match_key'), 'reason': 'no kickoff time',
                            'reason_code': 'no_kickoff'})
            continue
        if k > now:
            skipped.append({'match_key': r.get('match_key'), 'reason': 'kickoff is in the future',
                            'reason_code': 'not_yet_played', 'kickoff_utc': _iso(k)})
            continue
        if has_score(r) and not is_provisional_score(r):
            skipped.append({'match_key': r.get('match_key'), 'reason': 'already has a score',
                            'reason_code': 'already_has_a_score', 'kickoff_utc': _iso(k)})
            continue
        st = str(r.get('status') or '').strip().lower()
        if st in VOID_STATUSES:
            skipped.append({'match_key': r.get('match_key'), 'reason': 'status is %s' % st,
                            'reason_code': 'void', 'kickoff_utc': _iso(k)})
            continue
        cands.append(r)
    return cands, skipped


def competition_table(rows, now):
    """Per competition: past fixtures, how many carry a score, how many do not, and whether the competition
    has any coverage at all. This is the difference between a whole competition nobody covers and a gap."""
    past = [r for r in rows if kickoff(r) and kickoff(r) <= now]
    out = {}
    for r in past:
        c = r.get('competition_ar') or '(no competition)'
        e = out.setdefault(c, {'competition_ar': c, 'past': 0, 'scored': 0, 'missing': 0})
        e['past'] += 1
        if has_score(r):
            e['scored'] += 1
        else:
            e['missing'] += 1
    for e in out.values():
        e['coverage'] = 'none' if e['scored'] == 0 else ('gap' if e['missing'] else 'full')
    return sorted(out.values(), key=lambda e: (-e['missing'], -e['past'], e['competition_ar']))


# ------------------------------------------------------------------ resolving a fixture to a page
def keys_of(row):
    return [k for k in [row.get('match_key')] + list(row.get('legacy_keys') or []) if k]


def canon_ids(row):
    parts = str(row.get('canon') or '').split('|')
    if len(parts) == 3:
        return parts[1], parts[2]
    return None, None


def filgoal_id(row, fg_pages):
    for k in keys_of(row):
        rec = fg_pages.get(k) or {}
        if rec.get('filgoal_match_id'):
            return str(rec['filgoal_match_id'])
    for field in ('source_url', 'verified_url'):
        m = re.search(r'filgoal\.com/matches/(\d+)', str(row.get(field) or '') or
                      str((row.get('score') or {}).get(field) or ''))
        if m:
            return m.group(1)
    return None


def ys_match_id(row, stats_ids):
    for k in keys_of(row):
        if stats_ids.get(k):
            return str(stats_ids[k])
    m = re.search(r'ysscores\.com/ar/match/(\d+)', str(row.get('source_url') or ''))
    return m.group(1) if m else None


def game_utc(g):
    return parse_iso(g.get('startTime'))


def pick_game(row, games, crosswalk):
    """The one game in the day listing that is this fixture, or (None, reason, evidence).

    Exact evidence first: both sides' ys ids resolve through ys_365_crosswalk to competitor ids and one game
    carries that pair. Otherwise the kickoff narrows the listing to the games played at that minute and both
    team names have to agree - a name alone is never evidence, and two candidates is not a choice.
    """
    t = kickoff(row)
    window = dt.timedelta(minutes=KICK_WINDOW_MIN)
    near = [g for g in games if game_utc(g) and abs((game_utc(g) - t).total_seconds()) <= window.total_seconds()]
    h, a = canon_ids(row)
    ch, ca = crosswalk.get(h), crosswalk.get(a)
    if ch and ca:
        exact = [g for g in near
                 if str((g.get('homeCompetitor') or {}).get('id')) == str(ch)
                 and str((g.get('awayCompetitor') or {}).get('id')) == str(ca)]
        if len(exact) == 1:
            g = exact[0]
            ev = {'how': 'crosswalk pair', 'ys': [h, a], 'competitor_ids': [ch, ca],
                  'names': [(g.get('homeCompetitor') or {}).get('name'),
                            (g.get('awayCompetitor') or {}).get('name')]}
            return g, 'crosswalk pair', ev
    # The names and the competition are decided in one place for every lane (scripts/fixture_match.py): the tight
    # window first, then a single strong game in the wide window, a tie separated by the competition, and a refusal
    # when the competition does not separate it. This lane scored names on its own with its own floor, and the same
    # fixture read comp=0.00 here and 1.00 in another lane. The competition disagreement gate
    # below stays: a game that plays in another competition is not this fixture, however well the names agree.
    # The whole day listing goes in, not the 45-minute slice: the shared matcher owns the windowing now, and it has
    # a rule that matches one strong game on the same Cairo day at another hour. Handing it only the slice made
    # that rule unreachable from this lane.
    g, decision = fixture_match.pick(row, games)
    if not g:
        return None, decision.get('reason') or decision.get('state') or 'not this fixture', None
    # two clubs and the same minute is the match. A competition label is
    # supporting evidence, never a veto: no two clubs play each other twice in the same minute in two competitions,
    # and a label that disagrees is a naming difference between two sources until it is proven otherwise. The
    # verdict is recorded on the row so the disagreement stays visible instead of silently closing the fixture.
    ok_comp, comp_note = competition_agrees(row.get('competition_ar'), g.get('competitionDisplayName'))
    ev = {'how': decision.get('matched_by'), 'score': decision.get('score'),
          'orientation': decision.get('orientation'), 'competition': comp_note,
          'competition_differs': (not ok_comp),
          'comp': decision.get('comp'), 'comp_unknown': decision.get('comp_unknown'),
          'kickoff_delta_minutes': decision.get('kickoff_delta_minutes'),
          'names': [(g.get('homeCompetitor') or {}).get('name'), (g.get('awayCompetitor') or {}).get('name')]}
    why = 'names at that kickoff (%.2f, %s)' % (decision['score'], decision['orientation'])
    if decision.get('matched_by') == 'widened_day':
        why += ' on a %+.0f min kickoff difference (%s)' % (decision.get('kickoff_delta_minutes') or 0,
                                                            decision.get('resolved_by'))
    elif decision.get('matched_by') == 'one_side_at_kickoff':
        why += ' on one name only (%s side, other at %.2f)' % (decision.get('matched_side'),
                                                               decision.get('other_side_score') or 0)
    return g, why, ev


# ------------------------------------------------------------------ the run
def load_centre(src, refresh=False):
    """The published centre. A URL is read live and falls back to the repo copy; a path is read as a file."""
    if re.match(r'https?://', src or ''):
        try:
            body, _centre_read_at = fetch(src, 'centre.json', refresh)
            doc = json.loads(body)
            return doc, src
        except Exception as e:  # noqa: BLE001 - the repo copy is the same file, one cycle behind
            print('centre: %s unreadable (%s), reading %s' % (src, e, CENTRE_FILE))
            src = CENTRE_FILE
    with open(src, encoding='utf-8') as f:
        return json.load(f), src


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--centre', default=CENTRE_URL, help='the published centre: URL or path')
    ap.add_argument('--out', default=OUT)
    ap.add_argument('--report', default=None, help='write the per-competition report here (markdown)')
    ap.add_argument('--max-pages', type=int, default=MAX_PAGES)
    ap.add_argument('--refresh', action='store_true', help='ignore the page cache')
    ap.add_argument('--now', default=None)
    a = ap.parse_args(argv)
    now = parse_iso(a.now) if a.now else now_utc()

    doc, src = load_centre(a.centre, a.refresh)
    rows = doc.get('matches') or []
    print('centre: %d rows from %s (updated_at %s)' % (len(rows), src, doc.get('updated_at')))

    cands, skipped = select(rows, now)
    table = competition_table(rows, now)
    print('past fixtures with no score: %d (skipped %d)' % (len(cands), len(skipped)))
    for code, n in _tally(skipped, 'reason_code').items():
        # four different facts, four numbers: a single total says how much the tool looked at, not what it found
        print('  skipped %-20s %4d  %s' % (code, n, SKIP_CODES.get(code, '')))
    for e in table:
        if e['missing']:
            print('  %-34s past %3d  scored %3d  missing %3d  %s'
                  % (e['competition_ar'][:34], e['past'], e['scored'], e['missing'], e['coverage']))

    fg_pages = {}
    try:
        fg_pages = json.load(open(FG_PAGES, encoding='utf-8')).get('matches') or {}
    except Exception as e:  # noqa: BLE001 - no page ids is a smaller backfill, not a failure
        print('filgoal page ids: %s' % e)
    stats_ids = {}
    try:
        st = json.load(open(STATS, encoding='utf-8'))
        for row in st.get('matches') or []:
            if row.get('match_key') and row.get('fotmob_match_id'):
                stats_ids[row['match_key']] = str(row['fotmob_match_id'])
        for old, new in (st.get('key_map') or {}).items():
            if old in stats_ids and new not in stats_ids:
                stats_ids[new] = stats_ids[old]
    except Exception as e:  # noqa: BLE001
        print('match_stats ids: %s' % e)
    crosswalk = {}
    try:
        for p in json.load(open(CROSSWALK, encoding='utf-8')).get('pairs') or []:
            if p.get('ys_id') and p.get('c365'):
                crosswalk[p['ys_id']] = str(p['c365'])
    except Exception as e:  # noqa: BLE001
        print('crosswalk: %s' % e)

    days = {}
    day_read_at = {}    # cairo date -> the moment its 365 day listing came off the network (None = cache replay)
    cache_replays = 0
    pages = 0
    filled, open_rows = {}, []
    notes = {}          # match_key -> reasons gathered on the way, emitted only if the fixture stays open
    stopped = {}        # source -> the code that stopped it (403/429); that source is not read again this run

    def note(row, code, text):
        # the sentence a person reads, and the code a counter can count: a free-text-only reason cannot be totalled,
        # and a total with no per-row reason cannot be checked
        notes.setdefault(row.get('match_key'), []).append({'code': code, 'text': text})
    for row in cands:
        t = kickoff(row)
        cairo = (t + dt.timedelta(hours=2)).date().isoformat()
        reads = []

        # 1. filgoal: the page this repo already bound to this fixture
        fid = filgoal_id(row, fg_pages)
        if fid and pages < a.max_pages and 'filgoal' not in stopped:
            try:
                _body, _at = fetch(FG_MATCH % fid, 'fg_%s.html' % fid, a.refresh)
                if not _at:
                    cache_replays += 1
                reads.append(parse_filgoal(_body, fid, _at))
                pages += 1
            except FetchFailed as e:
                if e.code in (403, 429):
                    stopped['filgoal'] = e.code
                else:
                    note(row, 'page_unreadable', '%s unreadable: %s' % (FG_MATCH % fid, e))

        # 2. ysscores: the match id match_stats already resolved for this fixture
        mid = ys_match_id(row, stats_ids)
        if mid and pages < a.max_pages and 'ysscores' not in stopped:
            try:
                _body, _at = fetch(YS_MATCH % mid, 'ys_%s.html' % mid, a.refresh)
                if not _at:
                    cache_replays += 1
                reads.append(parse_ysscores(_body, mid, _at))
                pages += 1
            except FetchFailed as e:
                if e.code in (403, 429):
                    stopped['ysscores'] = e.code
                else:
                    note(row, 'page_unreadable', '%s unreadable: %s' % (YS_MATCH % mid, e))

        # 3. the 365 day listing, one request per Cairo date, shared by every fixture of that day
        y, m, d = cairo.split('-')
        ds = '%s/%s/%s' % (d, m, y)
        if cairo not in days and '365scores' not in stopped:
            try:
                _listing, _at = fetch_json(ALLSCORES % (ds, ds), 'day_%s.json' % cairo, a.refresh)
                days[cairo] = _listing.get('games') or []
                day_read_at[cairo] = _at
                if not _at:
                    cache_replays += 1
            except FetchFailed as e:
                days[cairo] = []
                if e.code in (403, 429):
                    stopped['365scores'] = e.code
                print('365 %s: %s' % (cairo, e))
        elif cairo not in days:
            days[cairo] = []
            day_read_at[cairo] = None
        g, why, ev = pick_game(row, days.get(cairo) or [], crosswalk)
        if g:
            r365 = parse_365(g, day_read_at.get(cairo))
            r365['match_evidence'] = ev or why
            r365['match_evidence']['listing'] = ALLSCORES % (ds, ds)
            reads.append(r365)
        else:
            note(row, 'no_365_game', 'no 365 game: %s' % why)

        # decide from what was read
        oriented = []
        for r in reads:
            o, side_note = orient(r, row)
            if o is None:
                note(row, 'page_not_oriented', '%s: %s' % (r['source'], side_note))
                continue
            o['side_note'] = side_note
            oriented.append(o)
        reads = oriented
        ended = [r for r in reads if read_status(r) == 'ended' and score_pair(r)]
        voided = [r for r in reads if read_status(r) in ('postponed', 'cancelled')]
        if voided:
            note(row, 'source_says_void', 'source says %s' % read_status(voided[0]))
            continue
        if not ended:
            states = ', '.join('%s=%s' % (r['source'], read_status(r)) for r in reads) or 'no source page found'
            note(row, 'no_source_says_ended', 'no source says the match ended (%s)' % states)
            continue
        pairs = {score_pair(r) for r in ended}
        if len(pairs) > 1:
            note(row, 'sources_disagree', 'sources disagree: %s' % '; '.join('%s %d-%d' % (r['source'], score_pair(r)[0], score_pair(r)[1])
                                                          for r in ended))
            continue
        home, away = pairs.pop()
        primary = ended[0]
        if not primary.get('read_at_utc'):
            # the page came out of the local cache. It was read at a moment this run cannot name, so the fixture is
            # not filled from it: a replay is not a read, and a row that says "read" must have been read.
            note(row, 'cache_replay_is_not_a_read',
                 '%s came from the page cache, which is not a read' % primary['source'])
            continue
        rec = {'home': home, 'away': away,
               'source': primary['source'],
               'state': 'two_source_agree' if len(ended) > 1 else 'single_source_%s' % primary['source'],
               'source_url': primary['url'],
               'read_at_utc': primary['read_at_utc'],
               'status': 'finished',
               'sources': [{'source': r['source'], 'url': r['url'], 'read_at_utc': r.get('read_at_utc'),
                            'cache_hit': r.get('cache_hit'), 'read_from': r.get('read_from'),
                            'score': list(score_pair(r)), 'status_text': r.get('status_text'),
                            'side_order': r.get('side_order'), 'competition': r.get('competition'), 'competition_ar': r.get('competition'),
                            'match_evidence': r.get('match_evidence')}
                           for r in ended]}
        if len(ended) > 1 and ended[1].get('read_at_utc'):
            # the second source is only a witness if it was read. A cache replay is a comparison with an older read.
            rec['verified_url'] = ended[1]['url']
            rec['verified_at'] = ended[1]['read_at_utc']
        # 2026-12-08 (parent): the page this pass already opened for the score also carries the goals. Carry
        # them, but only when they add up: a 2-2 printed with three goals is worse than an empty list, because
        # an empty list says 'not known' and a short list says 'this is what happened'. A page that disagrees
        # with its own score is recorded as incomplete and its list is not written.
        goal_read = next((r for r in ended if r.get('goals') is not None and r.get('read_at_utc')), None)
        if goal_read is not None:
            rec.update(goals_block(goal_read['goals'], home, away, goal_read['url'],
                                   goal_read['read_at_utc'], goal_read.get('disallowed')))
        filled[row['match_key']] = rec

    # one entry per fixture that is still open: a fixture can miss on one source and again on another, and
    # every one of those is the same unanswered question. A fixture that got a score is not open, whatever
    # a secondary source did on the way.
    merged = {}
    for k, seen in notes.items():
        if k in filled:
            continue
        merged[k] = {'match_key': k,
                     'reasons': [x['text'] for x in seen],
                     'reason_codes': [x['code'] for x in seen]}
    comp_of = {r.get('match_key'): r.get('competition_ar') for r in rows}
    for k, e in merged.items():
        e['competition_ar'] = comp_of.get(k)
        e['reason'] = '; '.join(e['reasons'])
    open_rows = sorted(merged.values(), key=lambda e: (e.get('competition_ar') or '', e['match_key']))

    # ---- the file the centre builder consumes
    out = {'schema': 'score-backfill/1',
           'generated_at': iso(now),
           'centre_source': src,
           'centre_updated_at': doc.get('updated_at'),
           'rule': ('A row is written only when a source page says the match ended and both goal counts are '
                    'numbers, and every row keeps the page URL and the read time it came from. A score a row '
                    'already carries is never touched, a postponed or cancelled fixture is never filled, and '
                    'a disagreement between two sources stays open instead of being averaged or picked.'),
           'rows': filled,
           'open': open_rows,
           'competitions': table,
           'counts': {'candidates': len(cands), 'filled': len(filled), 'open': len(open_rows),
                      'skipped': len(skipped), 'skipped_by_reason': _tally(skipped, 'reason_code'),
                      'open_by_reason': _tally(open_rows, 'reason_codes'),
                      'pages_read': pages, 'days_read': len(days),
                      'cache_replays': cache_replays},
           'skipped_rows': carry_the_skipped_rows_that_stopped_being_skipped(a.out, skipped, filled, now),
           'stopped_sources': stopped}
    with open(a.out, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
        f.write('\n')
    print('wrote %s: filled %d of %d, %d open, %d pages read'
          % (a.out, len(filled), len(cands), len(open_rows), pages))
    if cache_replays:
        # a replay is not a read, so it fills nothing and the number is printed rather than left in the file
        print('pages served from the local cache (not reads, filled nothing): %d' % cache_replays)

    if a.report:
        with open(a.report, 'w', encoding='utf-8') as f:
            f.write(report_md(out, rows, now))
        print('wrote %s' % a.report)
    return 0


def report_md(out, rows, now):
    """Before and after, per competition, plus why each open fixture is still open."""
    filled = out['rows']
    lines = ['# Score backfill', '',
             'Centre: %s (updated_at %s). Read at %s.' % (out['centre_source'], out['centre_updated_at'],
                                                         out['generated_at']), '',
             '| competition | past | had a score | no score before | filled | still open | coverage |',
             '| --- | ---: | ---: | ---: | ---: | ---: | --- |']
    per_comp_filled, per_comp_open = {}, {}
    key_comp = {r.get('match_key'): (r.get('competition_ar') or '(no competition)') for r in rows}
    for k in filled:
        c = key_comp.get(k, '(unknown)')
        per_comp_filled[c] = per_comp_filled.get(c, 0) + 1
    for o in out['open']:
        c = key_comp.get(o.get('match_key'), '(unknown)')
        per_comp_open[c] = per_comp_open.get(c, 0) + 1
    tot = {'past': 0, 'scored': 0, 'missing': 0, 'filled': 0, 'open': 0}
    for e in out['competitions']:
        c = e['competition_ar']
        f, o = per_comp_filled.get(c, 0), per_comp_open.get(c, 0)
        tot['past'] += e['past']; tot['scored'] += e['scored']; tot['missing'] += e['missing']
        tot['filled'] += f; tot['open'] += o
        if not (e['missing'] or f):
            continue
        lines.append('| %s | %d | %d | %d | %d | %d | %s |'
                     % (c, e['past'], e['scored'], e['missing'], f, o, e['coverage']))
    lines.append('| **all** | **%d** | **%d** | **%d** | **%d** | **%d** | |'
                 % (tot['past'], tot['scored'], tot['missing'], tot['filled'], tot['open']))
    lines += ['', '## Skipped, by why', '']
    for code, n in (out.get('counts', {}).get('skipped_by_reason') or {}).items():
        lines.append('- `%s` - %d - %s' % (code, n, SKIP_CODES.get(code, '')))
    lines += ['', '## Still open, by why', '']
    for code, n in (out.get('counts', {}).get('open_by_reason') or {}).items():
        lines.append('- `%s` - %d' % (code, n))
    lines += ['', '## Still open', '']
    for o in out['open']:
        codes = ', '.join(o.get('reason_codes') or [])
        lines.append('- `%s` - %s%s' % (o.get('match_key'), o.get('reason') or o.get('error') or o.get('stage'),
                                        (' [%s]' % codes) if codes else ''))
    return '\n'.join(lines) + '\n'


if __name__ == '__main__':
    sys.exit(main())
