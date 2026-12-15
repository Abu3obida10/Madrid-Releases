#!/usr/bin/env python3
"""Build per-match lineup files and per-team blocks from FotMob pages.

Why per-match files: the app runs on a TV with 1 GB of RAM and loads the lineup only when the
lineup tab is opened. One 4 MB match_lineups.json would be read by every screen; a 6 KB file per
match is read by one screen.

Sources: the FotMob match page (https://www.fotmob.com/match/<id>) and team page
(https://www.fotmob.com/teams/<id>/overview). The /api/matchDetails and /api/teams endpoints answer
404/401, so the pages are read and their __NEXT_DATA__ JSON parsed. Nothing is invented: a field the
page does not carry stays absent, and a lineup FotMob marks as predicted/lastStarting11/unavailable is
never written as an announced lineup.

Arabic names: FotMob carries Latin names only. A name is Arabic from player_names_ar.json when that
file has it (name_ar_source="curated", with its own source_url), else transliterated by the rules
below (name_ar_source="generated"), else absent with name_ar_source="missing". name_latin is always
kept.

Usage: build_match_details.py [--write] [--limit N] [--only-match KEY] [--skip-teams]
"""
import datetime as dt
import json
import feed_stamp
import os
import re
import sys
import threading
import time
import unicodedata
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from competition_display import display_ar  # noqa: E402
import lineup_index_merge  # noqa: E402  this run's fields onto the index as it stands at the write
from net_url import quote_url  # a url that carries text is quoted before it reaches the network
import pitch_coords  # the card's pitch in one place: a unit square and swapped axes are converted at the write
from stamp_fields import READ_CLOCK_FIELDS  # the read clock is not content: it must not move the write stamp

ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36'
LINEUP_DIR = 'lineups'
TEAM_DIR = 'team_blocks'
INDEX = 'lineups_index.json'
def is_owned(ent):
    return bool(ent) and ent.get('source') == OWNED_SOURCE


def replaces_owned(ent, key, standard):
    """Whether an announced sheet this run can see replaces an entry this lane would otherwise leave alone.

    Ownership is "do not downgrade", not "never replace": an entry the 365scores lane wrote is kept unless the
    entry is only a prediction and this run can see an announced sheet for the same match. Pulled out of the loop
    so the rule can be tested as a rule - the test that used to cover it grepped this file for a line of source,
    which broke the moment the line was reformatted and never tested the behaviour it named.
    """
    return is_owned(ent) and (ent or {}).get('lineup_type') == 'predicted' and key in standard


OWNED_SOURCE = '365scores'  # lineup_type/file entries written by the 365scores lane; this builder refuses to overwrite them
TEAM_INDEX = 'team_blocks_index.json'

# ---------------------------------------------------------------- the Arabic name
# The rule is closed. It built Arabic out of the Latin letter by letter, and measured against the spellings a
# source actually published it was wrong three times in four:
#
#   * 3,921 Latin/Arabic pairs a source states (365scores' Arabic athlete pages): 1,017 reproduced, 25.9%.
#   * 470 names on the live feed that a source states in Arabic: 133, 28.3%.
#   * 165 grounds in match_center.json that a source states in Arabic: 3, 1.8%.
#
# The misses are not spelling mistakes a table can be taught: Arabic does not write the short vowels the Latin
# spelling writes ("Rahman" is رحمن, not راهمان), six Arabic letters are three pairs the Latin does not
# distinguish (ع/أ/ا, ح/ه, ط/ت, ص/س, ض/د, ق/ك), and the ayn is not written at all ("Attia" is عطية). A ground's
# Arabic name is often not a transliteration either: "11 June Stadium" is ملعب طرابلس الدولي.
#
# So no Arabic is written here at all. A name is Arabic when a source states it - the curated table, the Arabic
# a page printed, the centre's stated spelling - and otherwise the Latin is published. "أبديل راهمان أوساما" is
# not a worse spelling of a name than "Abdel Rahman Osama"; it is a name that does not exist, printed in the
# type a reader takes for the name, which is why the Latin is the honest answer.

def translit(name, country=None):
    """Closed. Kept so a caller that predates this rule keeps working: it answers with no Arabic."""
    return None


def load_curated():
    try:
        d = json.load(open(os.path.join(ROOT, 'player_names_ar.json'), encoding='utf-8'))
        out = {}
        for latin, v in (d.get('names') or {}).items():
            if isinstance(v, dict) and v.get('ar'):
                out[latin.strip().lower()] = {'ar': v['ar'], 'url': v.get('source_url'), 'source': v.get('source')}
        return out
    except Exception:
        return {}


CURATED = load_curated()

# Which record the map holds for a Latin name, and whether a write may stamp `generated` on it, live in one place:
# scripts/player_names_rule.py. This module asks it instead of keeping its own copy of the fold, because a second
# copy is how `Julián Quiñones` missed the map and a generated spelling was drawn over a name the map already held.
import player_names_rule as names_guard  # noqa: E402

_fold_latin = names_guard.fold_latin
_AR_LETTER = names_guard._AR_LETTER
_SOUND = names_guard._SOUND
_letters = names_guard._letters
_sound = names_guard._sound
name_pair_score = names_guard.name_pair_score
REVIEW_SCORE = names_guard.REVIEW_SCORE
# MR_ROOT is honoured, so a test that builds a tree elsewhere reads that tree's map and not the repo's.
NAMES = names_guard.load(os.path.join(ROOT, 'player_names_ar.json'))


# The map is keyed by a Latin spelling, and the Arabic it carries is a name, not a translation of one.
# `Carlos Martinez -> كريستيان مارتينيز` sat in the published map and would have been drawn as a
# different person. Nothing offline proves a pair right; what can be done is to say which pairs do not
# look like the same name, and hand those to a reader. Arabic often prints the surname alone, so a
# flagged row is a question, not a verdict.


def name_block(latin, url, country=None):
    """Every name carries its Latin original and where the Arabic came from - a source, or nowhere."""
    latin = (latin or '').strip()
    c = CURATED.get(latin.lower())
    matched = 'exact'
    if not c:
        # an attested name wins over a generated one, and it stays attested when the two lanes spell
        # the Latin differently. The block says which lookup found it, because a name that does not
        # say where it came from is how a generated spelling got onto the screen in the first place.
        # The lookup refuses a fold that reaches a different given name, so `Jude Bellingham` does not
        # take the Arabic of the map's `Jobe Bellingham`, his brother.
        rec, how = NAMES.resolve(latin)
        if rec:
            c = {'ar': rec['ar'], 'url': rec.get('url'), 'source': rec.get('source')}
            matched = 'folded' if how == 'folded' else 'exact'
    if c:
        block = {'name_latin': latin, 'name_ar': c['ar'], 'name_ar_source': 'curated',
                 'name_ar_source_url': c.get('url') or url, 'source_url': url}
        if matched == 'folded':
            block['name_ar_matched'] = 'folded'
        score = name_pair_score(latin, c['ar'])
        if score < REVIEW_SCORE:
            # applied, and marked: the reader sees which names were never checked against the athlete.
            block['name_ar_review'] = 'the Arabic given name does not match the Latin given name (%.2f)' % score
        names_guard.guard_write(latin, block['name_ar_source'], NAMES)
        return block
    block = {'name_latin': latin, 'name_ar': None, 'name_ar_source': 'missing', 'source_url': url}
    # live at runtime: the day a generator comes back, this raises instead of writing `generated` over a name
    # the map holds. A name the map does not hold is the honest `missing` and never a made-up Arabic.
    names_guard.guard_write(latin, block['name_ar_source'], NAMES)
    return block


def venue_block(name, url, city=None, country=None):
    """The ground and its city: Latin original, and the Arabic only when a source states it.

    The city travels with the ground on the same contract. It had neither field before, so a block could
    carry a city in Latin and no word about why it had no Arabic.
    """
    latin = (name or '').strip()
    city = (city or '').strip() or None
    out = {}
    if latin:
        out.update({'name': latin, 'name_ar': None, 'name_ar_source': 'missing', 'source_url': url})
    if city:
        out.update({'city': city, 'city_ar': None, 'city_ar_source': 'missing'})
    return out or None

# ---------------------------------------------------------------- page cache
# one fixture sits inside the three-hour window for twenty-four fires, and every
# fire read its page again - forty minutes apart, for a page whose lineup cannot have changed in between.
# The cache keeps the page; what it never does is move the read time. A page served from the cache feeds the
# lineup doc and the head-to-head block with the instant it was really read, because a cached page stamped
# "now" would claim a read that never happened - the same defect as a freshness field inside the file it
# describes.
PAGE_CACHE = os.environ.get('MATCH_PAGE_CACHE') or os.path.join(ROOT, '.match_page_cache')
PAGE_TTL = int(os.environ.get('MATCH_PAGE_TTL') or 900)
PAGE_STATS = {'hit': 0, 'fetch': 0, 'unusable': 0}
PAGE_LOCK = threading.Lock()
# the flat TTL above was honest and useless - at this lane's own fifteen-minute
# cadence a page is already older than the TTL when the next fire asks for it, so it saved the duplicate fires
# and nothing else. What follows reuses a page only where re-reading it cannot tell us anything new.
XI_LEAD_MIN = int(os.environ.get('MATCH_XI_LEAD_MIN') or 60)   # a confirmed XI lands 44-49 minutes before kickoff
XI_TAIL_MIN = int(os.environ.get('MATCH_XI_TAIL_MIN') or 15)
PRE_KICKOFF_TTL = int(os.environ.get('MATCH_PRE_KICKOFF_TTL') or 3600)
BUCKETS = ('window', 'pre_kickoff', 'terminal', 'unknown_kickoff')
PAGE_BUCKETS = {b: {'fires': 0, 'hits': 0} for b in BUCKETS}
BUCKET_IDS = {b: [] for b in BUCKETS}
ID_SAMPLE = int(os.environ.get('MATCH_PAGE_LOG_IDS') or 40)
KICKOFF_DISAGREEMENTS = []


def parse_utc(value):
    """A timestamp from the feeds as an aware UTC instant, or None when it is not one."""
    if not value:
        return None
    try:
        t = dt.datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)


def page_status_of(pp):
    """What the page itself says about this match, or None when it says nothing.

    Owner 2026-12-08 (parent): "finished" is a status the page told us, never a fact inferred from the clock.
    A kickoff four hours ago is not a finished match - it is a delayed, abandoned or postponed one - so the
    page's own header.status (finished, started, cancelled) and its own utcTime are what get kept.
    """
    st = ((pp or {}).get('header') or {}).get('status')
    if not isinstance(st, dict) or not st:
        return None
    return {'finished': bool(st.get('finished')), 'started': bool(st.get('started')),
            'cancelled': bool(st.get('cancelled')), 'utc_time': st.get('utcTime')}


def entry_path(mid):
    return os.path.join(PAGE_CACHE, 'match-%s.json' % mid)


def read_entry(mid):
    """The cache entry for this fixture, or None: a cache file that will not parse is a miss, not a crash."""
    path = entry_path(mid)
    try:
        with open(path, encoding='utf-8') as f:
            kept = json.load(f)
    except (OSError, ValueError):
        if os.path.exists(path):
            with PAGE_LOCK:
                PAGE_STATS['unusable'] += 1
        return None
    return kept if isinstance(kept, dict) and kept.get('page') else None


def entry_age_ok(entry, ttl, now_dt):
    if not entry or ttl <= 0:
        return False
    read_at = parse_utc(entry.get('read_at_utc'))
    return bool(read_at) and (now_dt - read_at).total_seconds() < ttl


def note_bucket(bucket, mid, hit):
    with PAGE_LOCK:
        PAGE_BUCKETS[bucket]['fires'] += 1
        if hit:
            PAGE_BUCKETS[bucket]['hits'] += 1
        if len(BUCKET_IDS[bucket]) < ID_SAMPLE and mid not in BUCKET_IDS[bucket]:
            BUCKET_IDS[bucket].append(mid)


def page_json(mid, ttl=None, read_at=None):
    """The match page's pageProps and the UTC instant it was actually read.

    The entry keeps what the page said about the match (finished / started / cancelled / its own kickoff), so a
    later fire can reuse a finished fixture's page without re-reading it and without guessing from the clock.
    read_at is the instant to stamp; it is passed in so a decision taken against a given clock stamps that clock
    and not a second one, and so the tests can hold the clock still.
    """
    ttl = PAGE_TTL if ttl is None else ttl
    if ttl > 0:
        entry = read_entry(mid)
        if entry_age_ok(entry, ttl, dt.datetime.now(dt.timezone.utc)):
            with PAGE_LOCK:
                PAGE_STATS['hit'] += 1
            return entry['page'], entry.get('read_at_utc') or now()
    read_at = read_at or now()
    pp = get_json('https://www.fotmob.com/match/%s' % mid)
    with PAGE_LOCK:
        PAGE_STATS['fetch'] += 1
    try:
        os.makedirs(PAGE_CACHE, exist_ok=True)
        with open(entry_path(mid), 'w', encoding='utf-8') as f:
            json.dump({'url': 'https://www.fotmob.com/match/%s' % mid, 'read_at_utc': read_at,
                       'page_status': page_status_of(pp), 'page': pp}, f)
    except (OSError, ValueError):
        with PAGE_LOCK:
            PAGE_STATS['unusable'] += 1
    return pp, read_at


def page_for(mid, kickoff_utc=None, now_dt=None):
    """(page, the instant it was read, the bucket the decision fell in, 'cache' or 'fetch').

    The rule that cannot bend: inside [kickoff - XI_LEAD_MIN, kickoff + XI_TAIL_MIN] the page is always read.
    A confirmed XI lands 44 to 49 minutes before kickoff, that window is why this lane exists, and a hit served
    there would be a bug rather than a saving - tests/test_page_cache.py fails if one ever is. Outside it a page
    younger than PRE_KICKOFF_TTL is reused. A fixture whose last read said finished or cancelled is reused to
    the end of the UTC day, and that state comes from the page, never from the clock. A fixture with no kickoff
    on the centre gets the flat TTL: a guessed kickoff is worse than a read.
    """
    now_dt = now_dt or dt.datetime.now(dt.timezone.utc)
    ko = parse_utc(kickoff_utc)
    entry = read_entry(mid)
    st = (entry or {}).get('page_status') or {}
    if st.get('finished') or st.get('cancelled'):
        # the page said the match is over: reuse that read until the UTC day it was taken on is done. A date
        # comparison, not a shrinking TTL, so the last fire of the day does not re-read a finished match.
        bucket = 'terminal'
        read_at = parse_utc((entry or {}).get('read_at_utc'))
        fresh = bool(read_at) and read_at.date() == now_dt.date()
    elif ko is None:
        bucket, fresh = 'unknown_kickoff', entry_age_ok(entry, PAGE_TTL, now_dt)
    elif ko - dt.timedelta(minutes=XI_LEAD_MIN) <= now_dt <= ko + dt.timedelta(minutes=XI_TAIL_MIN):
        bucket, fresh = 'window', False
    else:
        bucket, fresh = 'pre_kickoff', entry_age_ok(entry, PRE_KICKOFF_TTL, now_dt)
    if fresh:
        note_bucket(bucket, mid, True)
        with PAGE_LOCK:
            PAGE_STATS['hit'] += 1
        return entry['page'], entry.get('read_at_utc') or now(), bucket, 'cache'
    note_bucket(bucket, mid, False)
    pp, read_at = page_json(mid, 0, now_dt.strftime('%Y-%m-%dT%H:%M:%SZ'))
    page_ko = parse_utc((page_status_of(pp) or {}).get('utc_time'))
    # the page's own kickoff against the canonical one: a disagreement is a bug to report, never a value to pick
    if ko and page_ko and ko != page_ko:
        KICKOFF_DISAGREEMENTS.append('%s centre %s vs page %s' % (mid, kickoff_utc, page_ko.strftime('%Y-%m-%dT%H:%M:%SZ')))
    return pp, read_at, bucket, 'fetch'


def cache_report():
    """What the cache actually saved this run, bucket by bucket, with ids to check a count against."""
    n = PAGE_STATS['hit'] + PAGE_STATS['fetch']
    print('match pages: %d fetched, %d from cache, %.0f%% hits (flat ttl %ds, %s)'
          % (PAGE_STATS['fetch'], PAGE_STATS['hit'], (100.0 * PAGE_STATS['hit'] / n) if n else 0.0,
             PAGE_TTL, PAGE_CACHE))
    print('page reuse: ' + ' | '.join(
        '%s fires %d hits %d' % (b, PAGE_BUCKETS[b]['fires'], PAGE_BUCKETS[b]['hits']) for b in BUCKETS))
    for b in BUCKETS:
        if BUCKET_IDS[b]:
            print('  %s ids: %s' % (b, ' '.join(BUCKET_IDS[b])))
    print('page reuse rules: inside [kickoff-%dm, kickoff+%dm] always read; before it reuse %ds; a page that said '
          'finished or cancelled reuse to the end of the UTC day; no kickoff -> flat %ds'
          % (XI_LEAD_MIN, XI_TAIL_MIN, PRE_KICKOFF_TTL, PAGE_TTL))
    if KICKOFF_DISAGREEMENTS:
        print('KICKOFF DISAGREES on %d fixture(s): %s'
              % (len(KICKOFF_DISAGREEMENTS), '; '.join(KICKOFF_DISAGREEMENTS[:5])))


# ---------------------------------------------------------------- fetching
class _PermanentRead(Exception):
    """A 4xx that a retry cannot fix: a dead id, or a read the source refused. Carries the code it was refused
    with, so the caller records `_PermanentRead: 404` rather than a bare exception name."""

    def __init__(self, message, code=None):
        super().__init__(message)
        self.code = code


def get_json(url, tries=3):
    last = None
    for _ in range(tries):
        try:
            req = urllib.request.Request(quote_url(url), headers={'User-Agent': UA})
            try:
                html = urllib.request.urlopen(req, timeout=25).read().decode('utf-8', 'replace')
            except urllib.error.HTTPError as e:
                if 400 <= int(getattr(e, 'code', 0) or 0) < 500 and e.code not in (408, 425, 429):
                    # a dead match id (404) or a refused read (403) answers the same
                    # way three times, and retrying it only adds requests to a source that has already said no.
                    # 429 is the one 4xx that is genuinely transient, so it keeps its retries and gets room.
                    raise _PermanentRead('%s %s' % (e.code, url), e.code)
                if e.code in (301, 302, 307, 308):
                    loc = e.headers.get('location') or ''
                    if loc.startswith('/'):
                        loc = 'https://www.fotmob.com' + loc
                    html = urllib.request.urlopen(urllib.request.Request(quote_url(loc), headers={'User-Agent': UA}), timeout=25).read().decode('utf-8', 'replace')
                else:
                    raise
            m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
            if not m:
                return None
            return json.loads(m.group(1))['props']['pageProps']
        except _PermanentRead:
            raise
        except Exception as e:  # noqa: BLE001 - one retry loop, the error is recorded by the caller
            last = e
            # a source that answers 429 is asking for room; one second is not room
            time.sleep(10 if getattr(e, 'code', None) == 429 else 1)
    raise last


def slug(key):
    return re.sub(r'[^A-Za-z0-9]+', '_', key).strip('_')


def existing_names(root):
    """match_key -> the name lineups/ already carries for it, without the .json.

    Owner 2026-12-08 (parent): the name under lineups/ is not a function of the key. The 365scores lane names its
    files from its own `|HHMM|` fixture key while the document inside carries `|HH:MM|`, so slug(key) names a second
    copy of a sheet that is already there - nine such files on 2026-12-08, each reachable only through the index's
    `file`. A name the tree already has wins; slug() is only for a fixture nothing has named yet.
    """
    out = {}
    d = os.path.join(root, LINEUP_DIR)
    if not os.path.isdir(d):
        return out
    for fn in sorted(os.listdir(d)):
        if not fn.endswith('.json'):
            continue
        try:
            with open(os.path.join(d, fn), encoding='utf-8') as f:
                doc = json.load(f)
                key = doc.get('match_key') if isinstance(doc, dict) else None
        except (OSError, ValueError):
            continue
        if key and key not in out:
            out[key] = fn[:-5]
    return out


def lineup_name(key, named=None):
    """The name this build writes for `key`: the one already on disk, or the slug when nothing has named it."""
    return (named or {}).get(key) or slug(key)


def now():
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())


def h2h_block_from_page(h2h, source_url, read_at):
    """Head-to-head from the SAME page read that gives the venue: no extra fetch, no new rate.

    Owner 2026-12-07 (team-numbers lane): the page carries content.h2h = {summary, matches[]} beside
    content.lineup and content.matchFacts, so the meetings cost nothing extra. Rows keep what FotMob
    states: utc, league name, both team ids and names, and the score string. A row that is not
    finished or has no score is not a meeting and is dropped. No Arabic name is invented here - the
    ids are ys team ids, so the screen side maps them through crests_by_id.json.
    """
    rows = []
    for m in (h2h or {}).get('matches') or []:
        st = m.get('status') or {}
        score = st.get('scoreStr') or ''
        if not st.get('finished') or '-' not in score:
            continue
        try:
            sh, sa = [int(x.strip()) for x in score.split('-')]
        except Exception:
            continue
        rows.append({'utc': (m.get('time') or {}).get('utcTime'),
                     'league_latin': (m.get('league') or {}).get('name'),
                     'home_id': str((m.get('home') or {}).get('id') or ''),
                     'away_id': str((m.get('away') or {}).get('id') or ''),
                     'home': (m.get('home') or {}).get('name'),
                     'away': (m.get('away') or {}).get('name'),
                     'score_home': sh, 'score_away': sa})
    rows.sort(key=lambda r: r.get('utc') or '', reverse=True)
    if not rows:
        return None
    return {'last5': rows[:5], 'source': 'FotMob match page (head-to-head block)',
            'source_url': source_url, 'read_at_utc': read_at}


# Owner 2026-12-15 11:38 Cairo (parent): no host is banned. The user's own words (13 Dec 00:13) authorise every
# source, and `publish_guard.py` has carried `BANNED_HOSTS = ()` since. This list was left behind, so a writer
# here could still refuse a host the policy allows.
BANNED_HOSTS = ()


def _host_is_banned(url):
    u = str(url or '').lower()
    return any(h in u for h in BANNED_HOSTS)


def match_page(mid, kickoff_utc=None):
    pp, page_read_at = page_for(mid, kickoff_utc)[:2]
    c = (pp or {}).get('content') or {}
    lu = c.get('lineup') or {}
    ib = ((c.get('matchFacts') or {}).get('infoBox') or {})
    venue = ib.get('Stadium') or {}
    ref = ib.get('Referee') or {}
    murl = 'https://www.fotmob.com/match/%s' % mid
    vb = (venue_block(venue.get('name'), murl, venue.get('city'), venue.get('country'))
          if venue else None)
    if vb:
        vb.update({'country': venue.get('country'),
                   'capacity': venue.get('capacity'), 'surface': venue.get('surface')})
    rb = None
    if ref.get('text'):
        rb = {'name': ref.get('text'), 'country': ref.get('country'), 'id': ref.get('id'),
              **name_block(ref.get('text'), murl, ref.get('country'))}
    out = {'lineup_type': lu.get('lineupType'), 'source': lu.get('source'),
           'venue': vb,
           'referee': rb,
           'h2h': h2h_block_from_page(c.get('h2h'), murl, page_read_at),
           # the instant this page was read, carried on the block so the lineup doc it feeds stamps the real
           # read and not the moment this run happened to start
           'page_read_at_utc': page_read_at,
           'sides': {}}
    for side in ('homeTeam', 'awayTeam'):
        s = lu.get(side) or {}
        # Parent 2026-12-13: a formation that does not say where it came from is a guess wearing a lineup's shape -
        # but the answer is not to stamp every side with this page's URL. `strip_banned_source.py` cleared
        # `source_url` on 354 shards on purpose, because fotmob.com and sofascore.com are banned sources and "a
        # removed link must not be republished". A side therefore carries the instant it was read always, and the
        # URL only when the page is not a banned source; when it is, the side says `source_url_absent` with the
        # reason instead of a link. An unstated formation still cannot publish - it just cannot be stated with a
        # link we are forbidden to republish.
        _banned = _host_is_banned(murl)
        out['sides'][side] = {
            'read_at_utc': page_read_at,
            **({'source_url': murl} if not _banned else {'source_url_absent': 'banned_source_removed'}),
            'team_id': s.get('id'), 'team_name_latin': s.get('name'), 'formation': s.get('formation'),
            'coach': name_block((s.get('coach') or {}).get('name'), 'https://www.fotmob.com/match/%s' % mid) if (s.get('coach') or {}).get('name') else None,
            'starters': [{
                'player_id': p.get('id'), 'shirt_number': p.get('shirtNumber'),
                'position_id': p.get('positionId'),
                **_pitch(p),
                **name_block(p.get('name'), 'https://www.fotmob.com/match/%s' % mid, p.get('ccode'))} for p in (s.get('starters') or [])],
            'bench': [{
                'player_id': p.get('id'), 'shirt_number': p.get('shirtNumber'),
                'position_id': p.get('positionId'),
                **name_block(p.get('name'), 'https://www.fotmob.com/match/%s' % mid, p.get('ccode'))} for p in (s.get('subs') or [])],
        }
    return out


def _pitch(p):
    """x/y in the card's contract (0..100, x across the width), or None for a coordinate that cannot be placed.

    FotMob measures a unit square with the depth in x: handed to the card unchanged, a side is drawn transposed and
    crushed against one edge. The conversion lives in pitch_coords and nowhere else (owner 2026-12-08), so this file
    asks it instead of carrying its own arithmetic.
    """
    x, y = pitch_coords.normalise((p.get('horizontalLayout') or {}).get('x'),
                                  (p.get('horizontalLayout') or {}).get('y'))
    return {'x': x, 'y': y}


def photo(pid):
    """FotMob's own player image, addressed by the id the page gave us (never a guessed id)."""
    return 'https://images.fotmob.com/image_resources/playerimages/%s.png' % pid if pid else None


def count_foreign(countries, home, code_to_name):
    """How many squad members play for a country other than the team's own, or None when that cannot be said.

    Owner 2026-12-09 (parent 12:07): the team's `country` is FotMob's three letter code (ESP, GER, USA) and each
    member's `country` is the full name (Spain, Poland), so the old `c != home` was true for every member of every team
    that is not the United States: 401 of 405 blocks printed "26 foreign of 26". Both sides now come from the page: a
    member is domestic when his country equals the team's, by name, or by the name the same page pairs with that
    code (a member row that carries both `cname` and `ccode`). When the page never pairs the team's code with a name,
    and no member's country equals it, the answer is None - not a count of everybody.
    """
    # `INT` is the code FotMob gives a national team, and a national squad is by
    # definition drawn from one country, so its foreign count is 0 - that is the definition of the squad, not a
    # guess from what the code means. Every other code that the page never pairs with a name stays None.
    if str(home or '').strip().lower() == 'int':
        return 0
    if not home or not countries:
        return None
    h = str(home).strip().lower()
    names = {h}
    paired = {str(k).strip().lower(): str(v).strip().lower() for k, v in (code_to_name or {}).items()}
    if h in paired:
        names.add(paired[h])
    if not any(str(c).strip().lower() in names for c in countries):
        return None
    return sum(1 for c in countries if str(c).strip().lower() not in names)


def team_page(tid):
    pp = get_json('https://www.fotmob.com/teams/%s/overview' % tid)
    fb = (pp or {}).get('fallback') or {}
    if not fb:
        return None
    team = fb[list(fb)[0]]
    det = team.get('details') or {}
    ov = team.get('overview') or {}
    st = team.get('stats') or {}
    groups = (team.get('squad') or {}).get('squad') or []
    url = 'https://www.fotmob.com/teams/%s/overview' % tid

    home_country = det.get('country')
    known_home = (home_country or '').strip().lower() in COUNTRY_PROFILE
    squad, coach, pos = [], None, {}
    code_to_name = {}   # (ccode -> cname) read off the squad itself, never from a table of ours
    for g in groups:
        for m in g.get('members') or []:
            role = ((m.get('role') or {}).get('key') or '')
            if role == 'coach' or g.get('title') == 'coach':
                coach = name_block(m.get('name'), url, m.get('cname') or m.get('ccode'))
                continue
            desc = m.get('positionIdsDesc')
            if m.get('id'):
                pos[str(m['id'])] = desc
            src_country = m.get('cname') or m.get('ccode')
            if m.get('cname') and m.get('ccode'):
                code_to_name[str(m['ccode']).strip().lower()] = str(m['cname']).strip().lower()
            prof_country = src_country if (src_country or '').strip().lower() in COUNTRY_PROFILE else (
                home_country if known_home else None)
            nb = name_block(m.get('name'), url, prof_country)
            if nb.get('name_ar_source') == 'generated':
                nb['name_ar_country'] = prof_country
            squad.append({'player_id': m.get('id'), 'shirt_number': m.get('shirtNumber'), 'position': desc,
                          'age': m.get('age'), 'country': src_country,
                          'goals': m.get('goals'), 'assists': m.get('assists'),
                          'yellow_cards': m.get('ycards'), 'red_cards': m.get('rcards'),
                          'group': g.get('title'), 'photo': photo(m.get('id')),
                          'market_value': m.get('transferValue'),
                          **nb})

    form = []
    for f in (ov.get('teamForm') or [])[:5]:
        t = f.get('tooltipText') or {}
        form.append({'date': (f.get('date') or {}).get('utcTime'), 'result': f.get('resultString'),
                     'score': f.get('score'), 'home': t.get('homeTeam'), 'away': t.get('awayTeam'),
                     'tournament': f.get('tournamentName'),
                     'match_url': 'https://www.fotmob.com' + (f.get('linkToMatch') or '') if f.get('linkToMatch') else None})

    team_stats = {}
    for row in st.get('teams') or []:
        h = (row.get('header') or '').strip().lower()
        v = (row.get('participant') or {}).get('value')
        if h:
            team_stats[h] = v

    table = {}
    tl = ov.get('table') or []
    entries = []
    if tl and isinstance(tl[0], dict):
        data = tl[0].get('data') or {}
        entries = [e for e in (data.get('tables') or []) if isinstance(e, dict)]
        if not entries and (data.get('table') or {}).get('all'):
            entries = [{'leagueName': data.get('leagueName'), 'table': data.get('table')}]
    best = None
    primary = det.get('primaryLeagueName') or ''
    for e in entries:
        for row in (e.get('table') or {}).get('all') or []:
            if str(row.get('id') or '') == str(tid):
                # a team can sit in more than one table (a conference and a shield); the league it plays in wins
                if best is None or (e.get('leagueName') or '') == primary:
                    best = (e.get('leagueName'), row)
    if best:
        table = {'position': best[1].get('idx'), 'points': best[1].get('pts'), 'played': best[1].get('played'),
                 'league': best[0]}

    tp = ov.get('topPlayers') or {}

    # upcoming fixtures: the team page carries the whole season list, so the next ones are already here.
    # "notStarted" plus a time still ahead is the test; the list also holds played matches.
    now_iso = time.strftime('%Y-%m-%dT%H:%M:%S', time.gmtime())
    af = ((team.get('fixtures') or {}).get('allFixtures') or {})
    upcoming = []
    for f in af.get('fixtures') or []:
        st = f.get('status') or {}
        t = st.get('utcTime')
        if not t or not f.get('notStarted') or t[:19] <= now_iso:
            continue
        tr = f.get('tournament') or {}
        hm, aw = (f.get('home') or {}), (f.get('away') or {})
        upcoming.append({'date': t, 'competition': display_ar(tr.get('name')), 'stage': tr.get('stage') or None,
                         'home': hm.get('name'), 'away': aw.get('name'),
                         'is_home': str(hm.get('id')) == str(tid),
                         'match_url': ('https://www.fotmob.com' + f['pageUrl']) if f.get('pageUrl') else None})
    upcoming.sort(key=lambda x: x['date'])

    def top(key, n=3):
        arr = ((tp.get(key) or {}).get('players') or [])[:n]
        return [{'player_id': p.get('id'), 'value': p.get('value'), 'country': p.get('ccode'),
                 'photo': photo(p.get('id')),
                 **name_block(p.get('name'), url, p.get('ccode'))} for p in arr]

    # the stars the screen shows: the three best rated, with what the squad table says they did
    byid = {str(p.get('player_id')): p for p in squad if p.get('player_id')}
    goal_of = {str(p.get('id')): p.get('value') for p in ((tp.get('byGoals') or {}).get('players') or [])}
    assist_of = {str(p.get('id')): p.get('value') for p in ((tp.get('byAssists') or {}).get('players') or [])}
    stars = []
    for p in ((tp.get('byRating') or {}).get('players') or [])[:3]:
        sp = byid.get(str(p.get('id'))) or {}
        # the squad row's own goals are empty on some teams; the top-player lists are the ones with numbers
        g_ = goal_of.get(str(p.get('id')), sp.get('goals'))
        a_ = assist_of.get(str(p.get('id')), sp.get('assists'))
        stars.append({'player_id': p.get('id'), 'rating': p.get('value'),
                      'position': sp.get('position'), 'goals': g_, 'assists': a_,
                      'contributions': (g_ + a_) if isinstance(g_, int) and isinstance(a_, int) else None,
                      'shirt_number': sp.get('shirt_number'), 'photo': sp.get('photo'),
                      'country': sp.get('country'),
                      **name_block(p.get('name'), url, sp.get('country'))})

    ages = [p['age'] for p in squad if isinstance(p.get('age'), int)]
    # a stat the page left unpopulated reads as a real zero on screen. If nobody on the squad has a
    # non-zero value for a field, the field is unpopulated for this team: publish null, not zero.
    for field in ('goals', 'assists', 'yellow_cards', 'red_cards'):
        if not any(isinstance(p.get(field), int) and p[field] > 0 for p in squad):
            for p in squad:
                p[field] = None

    vals = [p['market_value'] for p in squad if isinstance(p.get('market_value'), (int, float))]
    countries = [p.get('country') for p in squad if p.get('country')]
    home = det.get('country')
    foreign = count_foreign(countries, home, code_to_name)

    return {
        'schema': 'team-block/1', 'team_id': int(tid) if str(tid).isdigit() else tid,
        'name_latin': det.get('name'), 'country': home,
        'league': display_ar(table.get('league') or det.get('primaryLeagueName')),
        'league_full': display_ar(det.get('primaryLeagueName')),
        'upcoming': upcoming[:5],
        'next_match': upcoming[0] if upcoming else None,
        'table': {'position': table.get('position'), 'points': table.get('points'), 'played': table.get('played')} if table else None,
        'form': form,
        'coach': coach,
        'squad': {'count': len(squad), 'avg_age': round(sum(ages) / len(ages), 1) if ages else None,
                  'market_value_total': sum(vals) if vals else None,
                  'foreign_players': foreign if countries else None,
                  'players_with_country': len(countries),
                  'players_with_market_value': len(vals)},
        'players': squad,
        'stars': stars,
        'season_stats': {'clean_sheets': team_stats.get('clean sheets'),
                         'yellow_cards': team_stats.get('yellow cards'),
                         'red_cards': team_stats.get('red cards'),
                         'goals_per_match': team_stats.get('goals per match'),
                         'conceded_per_match': team_stats.get('goals conceded per match')},
        'top_players': {'by_goals': top('byGoals'), 'by_assists': top('byAssists'), 'by_rating': top('byRating')},
        'positions': pos,
        'source_url': url, 'read_at_utc': now(),
    }


def write_if_changed(path, doc, stamp='updated_at'):
    """Write only when something other than the timestamp changed.

    Every run would otherwise rewrite all 550 files and put 10 MB of identical JSON in the commit history.
    """
    # 2026-12-09 00:10 Cairo: the worker serves lineups/<name>.json - __LV_DIR_PATH in
    # worker/madrid-live.deployed is /^(match_details|lineups|player_stats)\// - so a document written here reaches a
    # screen exactly as expected_lineups.json does. Same normalisation as the predicted document: the eleven in
    # display order (goalkeeper first) and the fallback a screen draws when a player has no photo. Done before the
    # comparison below, so "unchanged" is judged on the document that would actually be written.
    import lineup_order
    lineup_order.normalise(doc)
    # 2026-12-13 (owner): the fields that recorded a host ban come off every document written here, before the
    # "unchanged" comparison, so a row that reads the placeholder does not also say which host it lost.
    import strip_banned_residue
    strip_banned_residue.strip(doc)
    try:
        old = json.load(open(path, encoding='utf-8'))
    except Exception:  # noqa: BLE001 - no previous file is simply a write
        old = None
    if isinstance(old, dict) and isinstance(doc, dict) and stamp:
        # 2026-12-11 (parent): the read clock is not content. A run that reads the same pages and writes the same
        # document carries `last_read_at` and nothing else, and comparing it here would rewrite the file - and move
        # `updated_at` with it - on a build that changed nothing. One list, from stamp_fields, so this comparison
        # and the publisher's agree about what a body is.
        a = {k: v for k, v in old.items() if k != stamp and k not in READ_CLOCK_FIELDS}
        b = {k: v for k, v in doc.items() if k != stamp and k not in READ_CLOCK_FIELDS}
        if a == b:
            return False
    elif old == doc:
        return False
    with open(path, 'w', encoding='utf-8') as f:
        feed_stamp.stamp_generated(doc)
        json.dump(doc, f, ensure_ascii=False, indent=1)
    return True


def carry_read_clock(doc, prev, field='last_read_at'):
    """Keep the read clock a previous document already carries.

    A build that did not read anything must not erase the instant the last run read it: `updated_at` says when the
    body changed, and this says when the pages were last read, and the two answers are different facts. The lane that
    read them writes it (scripts/write_read_clock.py); the builder only refuses to drop it.
    """
    if isinstance(prev, dict) and prev.get(field):
        doc[field] = prev[field]
    return doc


def scrub_generated_names(matches):
    """An Arabic name no page stated is not staged, and the page's Latin spelling stays on the entry.

    The centre prints `stadium_ar` when a row carries one and falls back to the Latin spelling when it does not; the
    referee has no Arabic fallback at all. A name built by rule from the Latin is not something a page said, so
    staging it here puts a transliteration on the card in the same type as a name a source stated, and the row has no
    way to say which one it is showing. The entry keeps `stadium` and `referee`, which are the page's own spellings,
    so nothing is left without a name to draw.

    Runs over the merged entries, not only this run's reads: an entry written before this rule keeps its Arabic in
    the file until something removes it, and the file is the thing the centre reads.

    Returns how many entries lost each field.
    """
    counts = {'stadium': 0, 'referee': 0}
    for entry in (matches or {}).values():
        if not isinstance(entry, dict):
            continue
        for field in ('stadium', 'referee'):
            if entry.get(field + '_ar_source') == 'generated':
                entry.pop(field + '_ar', None)
                entry.pop(field + '_ar_source', None)
                counts[field] += 1
    return counts


def count_rule_built_names(doc):
    """How many names in this block were built by rule and are still published.

    The parent's decision, 2026-12-11 17:18, reverses the withdrawal this function used to perform: a name with no
    decision in the map stays exactly as it is and is counted, and the count is a worklist for the map. The reason
    is the screen: 7,466 names changing their letters is a change the user sees and nobody asked for, and a
    slightly wrong Arabic beside a player is the lesser defect next to a Latin name inside an Arabic row.

    So nothing is withdrawn here. The function counts, so the number is printed on every run and a block that
    keeps a rule-built name says so out loud instead of looking clean.
    """
    found = [0]

    def walk(node):
        if isinstance(node, dict):
            if node.get('name_ar_source') == 'generated':
                found[0] += 1
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(doc)
    return found[0]


# kept so an older caller does not break on the rename; it counts now, it does not withdraw
scrub_team_block_names = count_rule_built_names


def carry_rule_built_names(doc, prev):
    """Put back the rule-built Arabic a name already had, when this build has nothing better for it.

    The parent, 2026-12-11 17:18: a name with no decision in the map keeps the spelling it has. Not scrubbing was
    not enough: a block rebuilt from the page has no Arabic at all for that name - FotMob prints Latin - so the
    next read of a file wiped every generated name it had. Measured an hour after the rule: 7,376 names back to
    null by one block rebuild, and the rule looked like it had never been applied.

    So the previous file is the record. A node this build would write with no Arabic takes the previous node's
    Arabic when the previous node said it was built by rule, and says where it came from. Nothing is invented here:
    the value is the one this repo already published, carried with the read time it was built from.

    Returns how many names were carried back.
    """
    if not isinstance(prev, dict):
        return 0
    before = {}
    stack = [prev]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            if node.get('name_ar_source') == 'generated' and node.get('name_ar'):
                key = str(node.get('player_id')) if node.get('player_id') is not None else None
                if key:
                    before[key] = node
                before.setdefault((node.get('name_latin') or '').strip().lower(), node)
            stack.extend(node.values())
        elif isinstance(node, list):
            stack.extend(node)
    carried = [0]

    def walk(node):
        if isinstance(node, dict):
            if 'name_latin' in node and not node.get('name_ar'):
                old = before.get(str(node.get('player_id'))) if node.get('player_id') is not None else None
                if old is None:
                    old = before.get((node.get('name_latin') or '').strip().lower())
                if old:
                    node['name_ar'] = old['name_ar']
                    node['name_ar_source'] = 'generated'
                    node['name_ar_carried'] = ('the previous block carried this rule-built spelling; no source '
                                               'states an Arabic name for it and the map does not hold it')
                    if old.get('name_ar_country'):
                        node['name_ar_country'] = old['name_ar_country']
                    carried[0] += 1
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(doc)
    return carried[0]


def rekey_lineup_shards(root, idx, limit=None):
    """Make the shard and the index agree about which match it is.

    Measured 2026-12-11: 232 entries named a file whose own `match_key` was the old slug form
    (`2026-12-01|10:00|kashiwa-reysol|cong-an-ha-noi-fc`) while the index keyed the same shard by the ys id form
    (`2026-12-01|10:00|ys:8699|ys:614354`). Two keys for one shard: the index is the key space the centre and the app
    use, so the index's key is written into the file, and the key the file carried is kept in `rekeyed_from` so the
    move is recorded rather than erased. Nothing is deleted and no entry is dropped.
    """
    entries = idx.get('matches') or {}
    rekeyed = 0
    for key, entry in entries.items():
        if not isinstance(entry, dict):
            continue
        rel = str(entry.get('file') or '')
        if not rel:
            continue
        path = os.path.join(root, rel)
        try:
            with open(path, encoding='utf-8') as fh:
                doc = json.load(fh)
        except (OSError, ValueError):
            continue
        if str(doc.get('match_key')) == str(key):
            continue
        doc['rekeyed_from'] = doc.get('match_key')
        doc['match_key'] = key
        write_if_changed(path, doc, stamp='read_at_utc')
        rekeyed += 1
        if limit and rekeyed >= limit:
            break
    return rekeyed


def recover_unindexed_lineups(root, idx, limit=None):
    """Give every lineup file on disk an index entry, and say where the entry came from.

    The index is the only reader a shard has: a file the index does not name is a file no screen can open. An entry
    is recovered from the file's own bytes (match_key, lineup_type, read_at_utc), so a recovered entry never claims
    a read the file does not record, and `recovered_from` says the entry was not built by a page read.
    """
    directory = os.path.join(root, LINEUP_DIR)
    try:
        names = sorted(os.listdir(directory))
    except OSError:
        return 0
    known = {str(entry.get('file')) for entry in (idx.get('matches') or {}).values() if isinstance(entry, dict)}
    added = 0
    for name in names:
        if not name.endswith('.json'):
            continue
        rel = '%s/%s' % (LINEUP_DIR, name)
        if rel in known:
            continue
        path = os.path.join(directory, name)
        try:
            with open(path, encoding='utf-8') as fh:
                doc = json.load(fh)
        except (OSError, ValueError):
            continue
        key = doc.get('match_key')
        if not key:
            continue
        if key in (idx.get('matches') or {}):
            # the key is already spoken for by another file. A second entry under one key would make the index
            # ambiguous, so the shard is named in `orphan_shards` with the reason: named, not silently dropped.
            orphans = idx.setdefault('orphan_shards', [])
            if not any(o.get('file') == rel for o in orphans if isinstance(o, dict)):
                orphans.append({'file': rel, 'match_key': key,
                                'reason': 'another entry in matches already holds this key'})
                added += 1
            continue
        idx.setdefault('matches', {})[key] = {
            'file': rel,
            'lineup_type': doc.get('lineup_type'),
            'home_team_id': doc.get('home_team_id'),
            'away_team_id': doc.get('away_team_id'),
            'bytes': os.path.getsize(path),
            'checked_at': doc.get('read_at_utc'),
            'recovered_from': 'the directory: this file was published and no entry named it',
        }
        added += 1
        if limit and added >= limit:
            break
    if added:
        idx.setdefault('counts', {})['matches'] = len(idx['matches'])
        idx['counts']['recovered'] = idx['counts'].get('recovered', 0) + added
    return added


def main():
    write = '--write' in sys.argv
    reindex = '--reindex' in sys.argv
    limit = int(sys.argv[sys.argv.index('--limit') + 1]) if '--limit' in sys.argv else 0
    offset = int(sys.argv[sys.argv.index('--offset') + 1]) if '--offset' in sys.argv else 0
    skip_teams = '--skip-teams' in sys.argv
    teams_only = '--teams-only' in sys.argv
    # the 15-minute lane reads only the fixtures inside three hours of kickoff, so the
    # reader has to be pointable at a handful of them instead of the whole fixture list. The flag was in this
    # file's usage line and nowhere in its code.
    only = {sys.argv[i + 1] for i, a in enumerate(sys.argv) if a == '--only-match' and i + 1 < len(sys.argv)}
    center = json.load(open(os.path.join(ROOT, 'match_center.json'), encoding='utf-8'))['matches']
    # match_stats keys and match_center keys are different forms of the same fixture (ys:867280 against a
    # team slug). The centre carries legacy_keys and match_stats carries rekeyed_from + key_map; a fixture is
    # joined on any of those, never on position or on a guessed id.
    stats = {}
    try:
        st = json.load(open(os.path.join(ROOT, 'match_stats.json'), encoding='utf-8'))
        for m in st['matches']:
            fid = m.get('fotmob_match_id')
            if not fid:
                continue
            for kk in (m.get('match_key'), m.get('rekeyed_from')):
                if kk:
                    stats[str(kk)] = str(fid)
        for a, b in (st.get('key_map') or {}).items():
            if a in stats:
                stats.setdefault(str(b), stats[a])
            if b in stats:
                stats.setdefault(str(a), stats[b])
    except Exception as e:  # noqa: BLE001 - a missing stats file means nothing to build
        print('match_stats unreadable: %s' % type(e).__name__)

    keys = [r['match_key'] for r in center]
    fid_for = {}
    for r in center:
        for kk in [r['match_key']] + list(r.get('legacy_keys') or []):
            if kk in stats:
                fid_for[r['match_key']] = stats[kk]
                break
    todo = [k for k in keys if k in fid_for][offset:]
    if only:
        todo = [k for k in todo if k in only]
    if limit:
        todo = todo[:limit]
    if reindex or teams_only:
        todo = []
    print('matches %d, with fotmob id %d, building %d' % (len(keys), len(fid_for), len(todo)))

    # the kickoff a page is reused on is the centre's, the same one the shards and the
    # gate read. match_stats carries its own kickoff; when the two disagree the page is read on the centre's time
    # and the disagreement is reported as a bug, never quietly picked from.
    ko_for = {}
    for r in center:
        for kk in [r['match_key']] + list(r.get('legacy_keys') or []):
            ko_for[kk] = r.get('kickoff_utc')
    try:
        for m in json.load(open(os.path.join(ROOT, 'match_stats.json'), encoding='utf-8'))['matches']:
            kk = next((x for x in [m.get('match_key')] + list(m.get('rekeyed_from') or []) if x in ko_for), None)
            a, b = parse_utc(ko_for.get(kk)), parse_utc(m.get('kickoff_utc'))
            if kk and a and b and a != b:
                KICKOFF_DISAGREEMENTS.append('%s centre %s vs match_stats %s'
                                             % (kk, ko_for.get(kk), m.get('kickoff_utc')))
    except Exception as e:  # noqa: BLE001 - a missing stats file only means no cross-check
        print('match_stats kickoff cross-check skipped: %s' % type(e).__name__)

    pages, errors = {}, {}
    with ThreadPoolExecutor(max_workers=12) as ex:
        def one(k):
            try:
                return k, match_page(fid_for[k], ko_for.get(k))
            except Exception as e:  # noqa: BLE001
                # the exception type alone made a dead match id (404) and a throttled
                # read (429) the same word in the index, so a permanent defect read as a transient one. The status
                # code is the fact that tells them apart; the type stays in front of it.
                code = getattr(e, 'code', None)
                return k, {'error': ('%s: %s' % (type(e).__name__, code)) if code else type(e).__name__}
        for k, v in ex.map(one, todo):
            if v.get('error'):
                errors[k] = v['error']
            else:
                pages[k] = v

    print('read %d pages, %d errors' % (len(pages), len(errors)))
    cache_report()
    standard = {k: v for k, v in pages.items()
                if v.get('lineup_type') == 'standard'
                and any((v['sides'].get(s) or {}).get('starters') for s in ('homeTeam', 'awayTeam'))}
    # FotMob says "standard" on some matches and then carries no starters at all. A file with no lineup
    # would put an empty pitch on the screen, so those are recorded in the index and not written.
    empty_standard = sorted(k for k, v in pages.items()
                            if v.get('lineup_type') == 'standard' and k not in standard)
    print('standard lineups: %d (empty standard: %d)' % (len(standard), len(empty_standard)))

    team_ids = sorted({str(s['team_id']) for v in pages.values() for s in v['sides'].values() if s.get('team_id')})
    if teams_only:  # rebuild the team blocks on their own: no match page needed, the ids are on disk
        team_ids = sorted(f[:-5] for f in os.listdir(os.path.join(ROOT, TEAM_DIR)) if f.endswith('.json'))[offset:]
        if limit:
            team_ids = team_ids[:limit]
    teams = {}
    if not skip_teams:
        with ThreadPoolExecutor(max_workers=12) as ex:
            def one_team(t):
                try:
                    return t, team_page(t)
                except Exception as e:  # noqa: BLE001
                    return t, {'error': type(e).__name__}
            for t, v in ex.map(one_team, team_ids):
                if v and not v.get('error'):
                    teams[t] = v
        print('teams %d, read %d' % (len(team_ids), len(teams)))

    posmap = {t: (v.get('positions') or {}) for t, v in teams.items()}
    lineups = {}
    for k, v in standard.items():
        doc = {'schema': 'match-lineup/1', 'match_key': k, 'fotmob_match_id': fid_for[k],
               'lineup_type': v['lineup_type'], 'lineup_source': v.get('source'),
               'venue': v.get('venue'), 'referee': v.get('referee'),
               # the head-to-head block comes off the same page read; without it here the per-match file the
               # feed builder actually reads never carries the meetings and the tab stays blank
               'h2h': v.get('h2h'),
               'source_url': 'https://www.fotmob.com/match/%s' % fid_for[k],
               'read_at_utc': v.get('page_read_at_utc') or now(),
               'home': None, 'away': None}
        for side, name in (('homeTeam', 'home'), ('awayTeam', 'away')):
            s = v['sides'][side]
            if not s.get('starters'):
                continue
            pm = posmap.get(str(s.get('team_id'))) or {}
            for grp in ('starters', 'bench'):
                for p in s[grp]:
                    p['position'] = pm.get(str(p.get('player_id')))
            doc[name] = {'team_id': s.get('team_id'), 'team_name_latin': s.get('team_name_latin'),
                         'formation': s.get('formation'), 'coach': s.get('coach'),
                         # 2026-12-13 (parent): mandatory with a formation. Measured on the tree: 1,386 sides
                         # carried a formation and not one of them said where it came from, so the shard was a
                         # claim nobody could check.
                         **({'source_url': s['source_url']} if s.get('source_url')
                            else {'source_url_absent': s.get('source_url_absent') or 'not_stated_by_the_source'}),
                         'read_at_utc': s.get('read_at_utc') or v.get('page_read_at_utc'),
                         'starters': s['starters'], 'bench': s['bench']}
        lineups[k] = doc

    # a file already on disk is a published lineup this run did not have to rebuild: the index counts it
    # instead of forgetting it, so the build can be run in slices without dropping earlier matches.
    present = set()
    try:
        present = {f[:-5] for f in os.listdir(os.path.join(ROOT, LINEUP_DIR)) if f.endswith('.json')}
    except OSError:
        pass
    # a lineup document is written only for the fixture its teams belong to, and the
    # club id it publishes is the CENTRE's id for that side - never the reading source's own id under a name that
    # means the centre's club id everywhere else. Measured on the 28 committed files for 2026-12-07: 48 of 56
    # sides did not match the centre, and four documents were lineups for other matches entirely (Pescara x
    # Mantova under a مالي تحت 17 key, Sporting Charleroi x Royal Antwerp under القادسية x الشمال). The index
    # happened to point at the right file for those keys; that was luck, not a rule. A refused document is logged
    # and not written, and the index entry it would have filled keeps no file.
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import lineup_team_ids as _ids  # noqa: E402 - sibling module, resolved here so tests can import the rule
    ids_centre = _ids.centre_by_key(center)
    ids_bindings = _ids.load_bindings(ROOT)
    ids_latin = _ids.load_latin_names(ROOT)
    corpus = []
    for _nm in sorted(present):
        try:
            corpus.append(json.load(open(os.path.join(ROOT, LINEUP_DIR, _nm + '.json'), encoding='utf-8')))
        except (OSError, ValueError):
            continue
    corpus.extend(lineups.values())
    ids_index = _ids.build_index(corpus, ids_centre)
    off_fixture = set()
    for _k in list(lineups):
        _ok, _why = _ids.document_matches_centre(lineups[_k], ids_centre, ids_bindings, ids_latin)
        if not _ok:
            off_fixture.add(_k)
            print('refused lineup %s: %s' % (_k, _why))
            del lineups[_k]
            continue
        # Parent 2026-12-13: a formation that does not say where it came from is a guess wearing a lineup's shape,
        # and the field is mandatory now. Measured on the tree before this line: 1,386 sides carried a formation and
        # not one carried a `source_url`. A document with a side that states one without the other is refused and
        # named, instead of publishing a claim nobody can check.
        _unstated = [n for n in ('home', 'away')
                     if (lineups[_k].get(n) or {}).get('formation')
                     and not ((lineups[_k].get(n) or {}).get('source_url')
                              or (lineups[_k].get(n) or {}).get('source_url_absent'))
                     or ((lineups[_k].get(n) or {}).get('formation')
                         and not (lineups[_k].get(n) or {}).get('read_at_utc'))]
        if _unstated:
            off_fixture.add(_k)
            print('refused lineup %s: %s carries a formation and says neither where it came from nor why it cannot '
                  'say, or carries no read time' % (_k, ' and '.join(_unstated)))
            del lineups[_k]
            continue
        _ids.apply(lineups[_k], ids_centre, ids_index)
    named = existing_names(ROOT)
    present_teams = set()
    try:
        present_teams = {f[:-5] for f in os.listdir(os.path.join(ROOT, TEAM_DIR)) if f.endswith('.json')}
    except OSError:
        pass

    # one player, one spelling: the team block knows his country, so the lineup is generated by the same
    # rules and the same country instead of by the country-less default.
    ctry, photo_of = {}, {}
    for _t, _v in teams.items():
        for _p in _v.get('players') or []:
            if not _p.get('player_id'):
                continue
            if _p.get('name_ar_country') or _p.get('country'):
                ctry[str(_p['player_id'])] = _p.get('name_ar_country') or _p.get('country')
            if _p.get('photo'):
                photo_of[str(_p['player_id'])] = _p['photo']
    for _doc in lineups.values():
        for _side in ('home', 'away'):
            _s = _doc.get(_side) or {}
            for _grp in ('starters', 'bench'):
                for _p in _s.get(_grp) or []:
                    _c = ctry.get(str(_p.get('player_id')))
                    if not _c or _p.get('name_ar_source') != 'generated':
                        continue
                    _p['country'] = _c
                    _p['name_ar'] = None if _p.get('name_ar_source') == 'generated' else _p.get('name_ar')
    # a photo comes from the team block for the same player id, never built from the id here
    for _doc in lineups.values():
        for _side in ('home', 'away'):
            _s = _doc.get(_side) or {}
            for _grp in ('starters', 'bench'):
                for _p in _s.get(_grp) or []:
                    _p['photo'] = photo_of.get(str(_p.get('player_id')))

    fresh = {'schema': 'lineups-index/1', 'updated_at': None,
             'note': 'one file per match under lineups/. lineup_type is the source value: standard means '
                     'announced. predicted / lastStarting11 / unavailable are never written as a lineup.',
             'counts': {'matches': len(keys), 'with_fotmob_id': len(fid_for),
                        'lineup_standard': len(present | {lineup_name(k, named) for k in lineups}),
                        'errors': 0},
             'matches': {}}
    # this writer replaces a file other lanes also write, so it starts from the document
    # it read rather than from a fresh dict. Building a new one dropped every top-level key this builder
    # does not author - the merge's export_merge stamp and the read-time aggregates - and every entry it
    # rewrote lost checked_at, source, source_by_side, rows and read_mode, because `ent` below carries four
    # fields. A writer that replaces a shared file has to know what it is not allowed to drop.
    try:
        prev = json.load(open(os.path.join(ROOT, INDEX), encoding='utf-8'))
    except Exception:  # noqa: BLE001 - a first run has no previous index
        prev = None
    if isinstance(prev, dict) and isinstance(prev.get('matches'), dict):
        idx = prev
        idx['counts'] = dict(prev.get('counts') or {})
        idx['counts'].update(fresh['counts'])
    else:
        idx = fresh
    kept_owned = 0
    # what this run authored per key, and what it removed on purpose: the two things the merge at the write site
    # re-applies onto the document that is on disk then (scripts/lineup_index_merge.py)
    updates, pops = {}, {}
    for k in keys:
        # one owner per lineup_type: an entry the 365scores lane wrote (source == OWNED_SOURCE) is not overwritten
        # by a FotMob refresh, which would reset it to lastStarting11 / not_read and silently empty the day shard.
        # A real change of state goes through the owner.
        # ownership is "do not downgrade", not "never replace". Venezia-Sassuolo
        # 2026-12-07 17:30 kept a 365 entry (lineup_type predicted, checked 15:08Z) while an announced sheet for the
        # same fixture sat in lineups/ read at 20:26Z, so the served shard said a predicted XI for a match that had
        # a real team sheet. An announced sheet this run can see replaces a predicted entry; every other 365 entry
        # stays the owner's, which is what this guard is for.
        prev_ent = idx['matches'].get(k)
        if is_owned(prev_ent) and not replaces_owned(prev_ent, k, standard):
            kept_owned += 1
            continue
        ent = {'file': None, 'lineup_type': None}
        doc = lineups.get(k)
        if doc is None and lineup_name(k, named) in present and k not in empty_standard and k not in off_fixture:
            try:
                doc = json.load(open(os.path.join(ROOT, LINEUP_DIR, lineup_name(k, named) + '.json'), encoding='utf-8'))
            except Exception:  # noqa: BLE001 - an unreadable file is reported as present, nothing more
                doc = {}
        if doc is not None:
            ent = {'file': '%s/%s.json' % (LINEUP_DIR, lineup_name(k, named)), 'lineup_type': 'standard',
                   'home_team_id': (doc.get('home') or {}).get('team_id'),
                   'away_team_id': (doc.get('away') or {}).get('team_id')}
        elif k in empty_standard:
            ent = {'file': None, 'lineup_type': 'standard',
                   'note': 'FotMob marks the lineup standard but carries no starters'}
        elif k in pages:
            ent = {'file': None, 'lineup_type': pages[k].get('lineup_type') or 'none'}
        elif k in errors:
            ent = {'file': None, 'lineup_type': None, 'error': errors[k]}
        else:
            continue  # this run did not look at the match: keep what the previous index said
        # merge into the entry that is there, never replace it: the fields this builder did not
        # author - checked_at, source, source_by_side, status_by_side, rows, read_mode - are not its
        # to drop, and dropping checked_at is how a fresh entry starts claiming to be a fresh read.
        merged = dict(idx['matches'].get(k) or {})
        merged.update(ent)
        authored, dropped = dict(ent), []
        if replaces_owned(idx['matches'].get(k), k, standard):
            # the entry now describes an announced sheet: the prediction's own fields go with the prediction, and the
            # source names the sheet that replaced it rather than the one that predicted it.
            for f in ('source_by_side', 'status_by_side', 'name_script', 'rows', 'read_mode', 'read_age_s'):
                merged.pop(f, None)
                dropped.append(f)
            merged['source'] = doc.get('lineup_source') or merged.get('source')
            merged['checked_at'] = doc.get('read_at_utc') or merged.get('checked_at')
            authored['source'] = merged['source']
            authored['checked_at'] = merged['checked_at']
        idx['matches'][k] = merged
        updates[k], pops[k] = authored, dropped
    # this file has several writers and a run can outlive another lane's push. At 03:17Z
    # the lineups lane typed six fixtures not_covered and recorded post_whistle_checks on ten; the 03:18Z cycle of
    # this lane wrote back the copy it had read before that and put the previous entries back. The keys this run
    # authored are re-applied to the document on disk now; a key it did not touch keeps what the file says, and a
    # key it did touch keeps every field it did not author.
    try:
        with open(os.path.join(ROOT, INDEX), encoding='utf-8') as fh:
            disk = json.load(fh)
    except Exception:  # noqa: BLE001 - no readable file means nothing newer to merge onto
        disk = None
    if isinstance(disk, dict) and isinstance(disk.get('matches'), dict):
        idx['matches'] = lineup_index_merge.merge_entries(disk['matches'], updates, pops)
    idx['counts']['errors'] = sum(1 for v in idx['matches'].values() if v.get('error'))
    idx['counts']['kept_owned_by_365'] = kept_owned
    # the app reads the index and never tries a file that is not there: every entry says whether the file
    # exists and how many bytes it is
    for ent in idx['matches'].values():
        f = ent.get('file')
        if not f:
            ent['bytes'] = None
            continue
        try:
            ent['bytes'] = os.path.getsize(os.path.join(ROOT, f))
        except OSError:
            ent['bytes'] = None

    tidx = {'schema': 'team-blocks-index/1', 'updated_at': now(),
            'note': 'one file per team under team_blocks/. Every field carries its Latin original; '
                    'name_ar_source says curated / generated / missing.',
            'counts': {'teams': len(present_teams | set(teams))}, 'teams': {}}
    prev_tidx = None
    try:
        prev = json.load(open(os.path.join(ROOT, TEAM_INDEX), encoding='utf-8'))
        prev_tidx = prev
        tidx['teams'].update(prev.get('teams') or {})
        tidx['aliases'] = dict(prev.get('aliases') or {})
    except Exception:  # noqa: BLE001
        tidx['aliases'] = {}
    carry_read_clock(tidx, prev_tidx)
    # the centre keys a team by its own team_id; where the page's id differs, say so instead of guessing
    center_by = {r['match_key']: r for r in center}
    docs_for_alias = {}
    for k, ent in idx['matches'].items():
        f = ent.get('file')
        if not f:
            continue
        try:
            docs_for_alias[k] = json.load(open(os.path.join(ROOT, f), encoding='utf-8'))
        except Exception:  # noqa: BLE001
            pass
    docs_for_alias.update(lineups)
    for k, doc in docs_for_alias.items():
        row = center_by.get(k) or {}
        for side in ('home', 'away'):
            s = doc.get(side) or {}
            tid_, cid = s.get('team_id'), row.get(side + '_team_id')
            if tid_ and cid is not None and str(tid_) != str(cid):
                tidx['aliases'][str(cid)] = str(tid_)
    for t, v in teams.items():
        tidx['teams'][t] = {'file': '%s/%s.json' % (TEAM_DIR, t), 'name_latin': v.get('name_latin')}
    for t in present_teams:
        if t in tidx['teams']:
            continue
        try:
            v = json.load(open(os.path.join(ROOT, TEAM_DIR, t + '.json'), encoding='utf-8'))
        except Exception:  # noqa: BLE001
            continue
        tidx['teams'][t] = {'file': '%s/%s.json' % (TEAM_DIR, t), 'name_latin': v.get('name_latin')}

    for ent in tidx['teams'].values():
        f = ent.get('file')
        try:
            ent['bytes'] = os.path.getsize(os.path.join(ROOT, f)) if f else None
        except OSError:
            ent['bytes'] = None

    # the head-to-head block sits on the same page read as the lineup, and the
    # details screen is the one that shows it. It is published as its own file instead of being added to the
    # per-match lineup files: a lineup file that exists keeps its exact shape, an app that reads it sees nothing
    # new, and no fixture without a published XI gets a file that looks like one. A key read once keeps its
    # block until a later read replaces it.
    h2h_path = os.path.join(ROOT, 'data', 'fotmob_page_h2h.json')
    page_h2h = {}
    if os.path.exists(h2h_path):
        try:
            page_h2h = dict((json.load(open(h2h_path, encoding='utf-8')) or {}).get('matches') or {})
        except (OSError, ValueError):
            page_h2h = {}
    added_h2h = 0
    for k, v in pages.items():
        if v.get('h2h'):
            if page_h2h.get(k) != v['h2h']:
                added_h2h += 1
            page_h2h[k] = v['h2h']
    page_h2h_doc = {'schema': 'fotmob-page-h2h/1',
                    'note': 'Head-to-head block from the FotMob page read for each fixture. Written by the lineup '
                            'lane because that is where the page is read; read by the match-details builder. A key '
                            'is present only when the page carried a block.',
                    'matches': page_h2h,
                    'counts': {'matches': len(page_h2h)}}
    print('page h2h blocks %d (%d new or changed)' % (len(page_h2h), added_h2h))
    # the count is the list, not this run's key set: a run that looked at three matches used to leave
    # counts.matches saying three while the file carried five hundred
    idx['counts']['matches'] = len(idx['matches'])
    print('lineup files %d, team files %d' % (len(lineups), len(teams)))
    if not write:
        print('dry run: nothing written')
        return 0
    os.makedirs(os.path.join(ROOT, LINEUP_DIR), exist_ok=True)
    os.makedirs(os.path.join(ROOT, TEAM_DIR), exist_ok=True)
    for k in empty_standard:
        stale = os.path.join(ROOT, LINEUP_DIR, lineup_name(k, named) + '.json')
        if os.path.exists(stale):
            os.remove(stale)
    for k, doc in lineups.items():
        write_if_changed(os.path.join(ROOT, LINEUP_DIR, lineup_name(k, named) + '.json'), doc, stamp='read_at_utc')
    left_generated = carried_names = 0
    for t, v in teams.items():
        v.pop('positions', None)
        path = os.path.join(ROOT, TEAM_DIR, '%s.json' % t)
        # a rebuild has no Arabic to write for a name the map does not hold, so the spelling this file already
        # published comes back rather than being lost to the next page read
        try:
            with open(path, encoding='utf-8') as fh:
                prev_block = json.load(fh)
        except (OSError, ValueError):
            prev_block = None
        carried_names += carry_rule_built_names(v, prev_block)
        # counted, never withdrawn: the parent's rule is that a name with no decision in the map stays as it is
        left_generated += count_rule_built_names(v)
        write_if_changed(path, v, stamp='read_at_utc')
    if left_generated:
        print('team blocks: %d name(s) built by rule left in place (%d of them carried from the file this run '
              'rewrote); a worklist for player_names_ar.json, not a defect in the block'
              % (left_generated, carried_names))
    # the marker is the content, not the clock. This index carried the build second on
    # every run, so a 15-minute lane that rebuilt today's shard from it restamped the shard every quarter of an
    # hour while nothing in the XI had changed. The marker now moves only when the entries do.
    if prev and prev.get('updated_at') and (prev.get('matches') or {}) == idx['matches']:
        idx['updated_at'] = prev['updated_at']
    else:
        idx['updated_at'] = now()
    # 2026-12-11 (state contract §13): a lineup file on disk that no index entry names is a published file with no
    # reader. Measured that day: 232 files keyed by the hash form (`h967e627d`) while the index held only `ys:` keys,
    # so the shard was served and nothing could find it. The entry is recovered from the file itself and says so -
    # nothing is invented, and no file is deleted.
    _rekeyed = rekey_lineup_shards(ROOT, idx)
    if _rekeyed:
        print('lineups_index: %d shard(s) carried a key the index does not use and now carry the index\'s key '
              '(the old one kept in rekeyed_from)' % _rekeyed)
    _recovered = recover_unindexed_lineups(ROOT, idx)
    if _recovered:
        print('lineups_index: %d file(s) on disk had no entry and now carry one (recovered from the file)' % _recovered)
    write_if_changed(os.path.join(ROOT, INDEX), idx)
    write_if_changed(os.path.join(ROOT, TEAM_INDEX), tidx)
    # staging for the centre lane: stadium and referee in Arabic, keyed by the centre's own match_key.
    # build_match_center.py fills an empty stadium_ar / referee_ar from this and never overwrites one.
    # a rule-built Arabic name is not staged, for the stadium and the referee alike: the entry carries the
    # spelling the page printed (`stadium`, `referee`) and the Arabic only when a page stated it.
    vr = {'schema': 'venue-ref/1', 'updated_at': None,
          'note': 'FotMob match page: stadium and referee. `stadium` and `referee` are the Latin spellings the page '
                  'printed and ride along on every entry; `stadium_ar` and `referee_ar` are carried only when a page '
                  'stated the Arabic, never a name built by rule.', 'matches': {}}
    try:
        old = json.load(open(os.path.join(ROOT, 'data', 'match_venue_ref.json'), encoding='utf-8'))
        vr['matches'].update(old.get('matches') or {})
    except Exception:  # noqa: BLE001 - a first run has nothing to merge
        old = None
    for k, v in pages.items():
        vb, rb = v.get('venue') or {}, v.get('referee') or {}
        if not vb and not rb:
            continue
        vr['matches'][k] = {
            'stadium': vb.get('name'), 'stadium_ar': vb.get('name_ar'),
            'stadium_ar_source': vb.get('name_ar_source'),
            'city': vb.get('city'), 'country': vb.get('country'), 'capacity': vb.get('capacity'),
            'referee': rb.get('name'), 'referee_ar': rb.get('name_ar'),
            'referee_ar_source': rb.get('name_ar_source'),
            'source_url': 'https://www.fotmob.com/match/%s' % fid_for.get(k, ''), 'read_at_utc': now()}
    scrubbed = scrub_generated_names(vr['matches'])
    if scrubbed['stadium'] or scrubbed['referee']:
        print('venue/referee: %d stadium and %d referee name(s) built by rule not staged'
              % (scrubbed['stadium'], scrubbed['referee']))
    os.makedirs(os.path.join(ROOT, 'data'), exist_ok=True)
    # same rule as the index above - the marker is the content. A partial read that
    # found nothing new must not restamp a file the centre lane reads every ten minutes.
    if old and old.get('updated_at') and (old.get('matches') or {}) == vr['matches']:
        vr['updated_at'] = old['updated_at']
    else:
        vr['updated_at'] = now()
    write_if_changed(os.path.join(ROOT, 'data', 'match_venue_ref.json'), vr)
    write_if_changed(os.path.join(ROOT, 'data', 'fotmob_page_h2h.json'), page_h2h_doc)
    print('venue/referee staged %d' % len(vr['matches']))
    print('written')
    return 0


if __name__ == '__main__':
    sys.exit(main())
