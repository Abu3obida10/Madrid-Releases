#!/usr/bin/env python3
"""Build the deep per-match dataset the details screen reads: one file per match plus an index.

One file per match for the same reason the lineups use one: the screen opens one match, and a single
multi-megabyte document would be read by every screen on a 1 GB device.

Rules this builder keeps, because a wrong value on this screen is worse than an empty one:

* Nothing is invented, derived or averaged. Every value carries the source that stated it, its URL
  and the time it was read, field by field - not only row by row.
* A field no source published is written as absent with the reason it is absent:
    not_probed   - no source page has been read for this fixture
    not_read_this_cycle - a page has been read for this fixture, but the page that states this field was not
                    read this cycle: the row is probed and the field is waiting on a read, not unread
    probed_empty - a page was read for this fixture and it did not carry the field
    removed_unwitnessed - the previous build published the field, this build has no value for it, and no page
                    read this cycle states it: the row is stopped and says the removal was not witnessed
* Two sources that disagree are both written, with both sources, in `conflicts`. Nothing picks a
  winner. A difference that is only a spelling of the same name, where one side was built by rule,
  goes in `renderings` instead and says so.
* The channel, commentator and satellite half belongs to the channel lane and is deliberately not
  here.

Sources read here: FotMob match page (venue, city, capacity, referee), FotMob team page (form,
coach), FotMob h2h block, filgoal match page (Arabic venue, country, round, coaches, referee when it
prints one), ysscores match page (Arabic stadium, referee, round), and the files the other lanes
already publish (stats, events, h2h).

Usage: build_match_details_feed.py [--write] [--limit N] [--only-match KEY]
"""
import arabic_fields  # noqa: E402
import arabic_names_by_id  # noqa: E402  an Arabic name linked to a person by id  the one implementation of the `_ar` rule
import name_script
from read_ys_match_pages import row_named_match_id, url_names_match
import player_names_rule as names_guard  # noqa: E402  the name map, asked before a name is left Latin
import person_name  # noqa: E402  one matcher for a person's name, shared with the centre lane
import referee_names_ar  # noqa: E402  the Arabic referee name and a written reason when there is none
import difflib
import calendar
import datetime
import json
import html
import os
import re
import sys
import time
import unicodedata
import calendar
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from match_identity import app_stats_key  # noqa: E402
from competition_display import display_ar  # noqa: E402
import club_name_key  # noqa: E402  one key for a club name, so a table row is not matched by eye
import team_names  # noqa: E402  the decided Arabic name per team id, data/team_names.json
import carry_mark  # noqa: E402  a carried value says which file it came from and how old its read is
import check_layer_freshness as freshness  # noqa: E402  a write reports how old the file it replaced was
import publish_guard  # noqa: E402  the one predicate for a host the owner forbids, and the record a row keeps
# Owner 2026-12-17 (parent 22:11 Cairo): this writer published the score it read and never the proved correction, so a
# corrected fixture carried two numbers on two screens. One corrections file, read by every builder that writes a
# score - the same import the centre makes, not a copy of the rule.
import score_corrections  # noqa: E402
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ar_text as ar  # noqa: E402  the one Arabic fold
from net_url import quote_url  # a url that carries text is quoted before it reaches the network
import channel_name_key as nk  # noqa: E402  the one key a channel name folds to, so the registry is asked the same question everywhere

ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = 'match_details'
INDEX = 'match_details/index.json'   # inside the served match_details/ path: fetched by path, no worker change


def competition_label(raw):
    """The competition name this feed publishes: the display layer's, never the raw source string.

    The centre, the tables and the scorers all read competition_display.DISPLAY_AR, and
    the feed glues a stage onto the competition name with a pipe that the launcher cannot split. This file was the
    one path still publishing the raw label - one index row and its match file kept showing
    "الدوري الإنجليزي | الدرجة الأولى" after the centre had dropped the pipe. The label here is display only: the
    filgoal comparison and the conflict records keep the raw centre string, so the matching layer and the display
    layer do not mix. An unknown label passes through untouched.
    """
    return display_ar(raw)

S_FOTMOB_MATCH = 'FotMob match page'
S_FOTMOB_TEAM = 'FotMob team page'
S_FOTMOB_H2H = 'FotMob match page (head-to-head block)'
S_FILGOAL = 'filgoal match page'
S_EFA = 'EFA referee appointments (efa.com.eg)'
S_YS = 'ysscores match page'
S_CENTRE = 'published match_center.json'
S_ARCHIVE = '365scores team results (data/team_results_365.json)'
S_STATS = 'match_stats.json'
S_EVENTS = 'match_events.json'
S_H2H = 'match_h2h.json'
S_REF_TABLE = 'data/referee_names_ar.json (curated referee Arabic table)'
S_COACH_NAMES = 'data/coach_names_ar.json (curated coach Arabic table)'
S_365 = '365scores game endpoint'
S_CLUB_PROFILE = 'club_profile/index.json (FotMob team page)'
S_TEAM_PAGE = 'team_blocks/<team id>.json (FotMob team page)'
S_CRESTS = 'team_crests.json (ysscores crest table)'
S_PLAYER_NAMES = 'player_names_ar.json (curated Arabic player names)'
G365_FILE = 'data/fixture_365_ids.json'
G365_CACHE = '.365_cache'
# The id maps are a cache the build fills, not a source a person edits. The resolver's
# own file is read here (until now only build_match_stats.py read it), and a fixture the build is about to read
# without an id is resolved with the resolver's own proof and written back into the map.
ID_FIXES_FILE = 'data/fotmob_id_fixes.json'
ID_MAP_FILE = 'data/fotmob_match_ids.json'
ID_RESOLVE_WINDOW_DAYS = 10
# The window is not symmetric, and the asymmetry is the whole point. Forward, ten days is right: a fixture further
# out than that is not read for h2h yet, so an id bought for it buys nothing. Backward, ten days was wrong, because
# `build_match_h2h.py` backfills 400 days (`backfill_days`) and only queues a fixture it holds an id for - so a
# fixture older than ten days could never be given the id that would let the backfill read it. Measured on the
# served pair 2026-12-11: 751 of 1,063 rows carry no FotMob id, and every one of them is within 12 days of now -
# 265 still to be played, 486 already played and waiting behind a window that had already closed on them. The back
# bound is paired with the h2h backfill on purpose: an id is resolved for exactly as far back as something reads it.
ID_RESOLVE_BACK_DAYS = 400
MATCH_PAGE_URL = 'https://www.fotmob.com/match/%s'
MATCH_PAGE_CACHE = '.match_page_cache'
# A provenance field that says where a name came from cannot stop at "a match page"
# when two publishers both print one. A wrong coach from one is not the same bug as a wrong coach from the other.
ROUTE_MATCH_PAGE = 'match_page: %s'
ROUTE_TEAM_OVERVIEW = 'team_overview'
MATCH_PAGE_PUBLISHER = 'FotMob'
FILGOAL_PUBLISHER = 'FilGoal'


def coach_route(publisher):
    """The route that named a coach, named by publisher."""
    return ROUTE_MATCH_PAGE % publisher


def coach_route_is_match_page(kind):
    """Whether a coach route is a page about this match, whichever publisher printed it."""
    return str(kind or '').startswith('match_page')
UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36'
GAME_365_URL = ('https://webws.365scores.com/web/game/?appTypeId=5&langId=27'
                '&timezoneName=Africa/Cairo&userCountryId=63&gameId=%s')
# A name is written into `name_ar` or `name_latin` by the script it is actually in, not by which field had room.
ARABIC_TEXT = re.compile('[\u0600-\u06FF]')
# The Latin side of the same question: a value written only in Latin letters belongs in `name_latin`.
LATIN_TEXT = re.compile('[A-Za-z]')


def name_close(a, b):
    """Whether two spellings name the same club for the purpose of checking a source's own row.

    The age-group words are dropped first: 365 writes "إسبانيا تحت 17" where the centre writes "إسبانيا",
    and that difference alone would reject the right game.
    """
    def n(x):
        x = re.sub(r'(?i)(تحت|u)\s*-?\s*(1[5-9]|2[0-3])(?![0-9])', ' ', str(x or ''))
        x = re.sub(r'[^\w\u0600-\u06ff ]', ' ', x)
        return re.sub(r'\s+', ' ', x).strip().lower()
    if not n(a) or not n(b):
        return False
    if n(a) == n(b) or same_name(a, b):
        return True
    return difflib.SequenceMatcher(None, n(a), n(b)).ratio() >= 0.85


def load_365_ids():
    """fixture match_key -> a 365 game id the resolver proved, and nothing else.

    Only a proven id is used. The resolver matched both club names and the kickoff inside a minute, and a
    guessed id here would put another match's stadium and referee on this row.
    """
    doc = load(G365_FILE) or {}
    out = {}
    for mk, row in (doc.get('fixtures') or {}).items():
        if isinstance(row, dict) and row.get('state') == 'resolved' and row.get('game_365_id'):
            out[mk] = int(row['game_365_id'])
    return out


# 365 marks a finished game with this status group; anything else is a match that can still gain numbers.
FINISHED_365_STATUS_GROUP = '4'


def game_365_is_final(reply):
    """Whether a 365 reply is a finished match, so a cached copy of it can stand for a live read.

    A reply written before kickoff carries empty lineups and no per-player numbers, and reusing it makes that
    emptiness permanent: 332 published documents said the game states no player numbers while the same game read
    live carried 31 rows. Only a finished game is cached as final; a match still to be played, or being played, is
    read again on every build.
    """
    game = (reply or {}).get('game') or {}
    return str(game.get('statusGroup')) == FINISHED_365_STATUS_GROUP


# A cycle that reads for longer than this publishes what it has instead of running until the job is killed. The
# lane's job timeout is 25 minutes and a normal cycle spends about 17 of them reading 979 pages; a source that goes
# slow turns that into a run that dies with nothing published. Measured 2026-12-11: an offline build of the same
# tree takes 56 seconds, so the read phase is the whole risk. A page not read inside the budget says
# `read_budget_exhausted`, which the counter buckets as unknown - an honest hole rather than a dead cycle.
READ_BUDGET_SEC = int(os.environ.get('MATCH_DETAILS_READ_BUDGET_SEC') or 900)
_READ_DEADLINE = None
_READ_BUDGET_HIT = []


def read_deadline_start():
    """Start the read phase's clock. Called once, before the pages are read."""
    global _READ_DEADLINE
    _READ_DEADLINE = time.monotonic() + READ_BUDGET_SEC
    return _READ_DEADLINE


def read_budget_spent():
    """True once the read phase has used its whole budget; the first page that sees it records why."""
    if _READ_DEADLINE is None:
        return False
    if time.monotonic() < _READ_DEADLINE:
        return False
    if not _READ_BUDGET_HIT:
        _READ_BUDGET_HIT.append(time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()))
        print('read budget: %d seconds spent, the remaining pages are not read this cycle' % READ_BUDGET_SEC)
    return True


def game_365(game_id, refresh=False):
    """One 365 game, cached on disk so a fixture is read once per build rather than once per field."""
    path = os.path.join(ROOT, G365_CACHE, 'game_%s.json' % game_id)
    if not refresh and os.path.exists(path):
        try:
            with open(path, encoding='utf-8') as f:
                cached = json.load(f)
            # A cached reply for a match that has not finished is a snapshot, not an answer: it is read again, so a
            # game that has since kicked off, scored or ended is not published as the empty state it had at first.
            if game_365_is_final(cached):
                return cached
        except (OSError, ValueError):
            pass
    url = GAME_365_URL % game_id
    if read_budget_spent():
        return {'error': 'read_budget_exhausted: the read phase used its %d seconds' % READ_BUDGET_SEC,
                'source_url': url}
    try:
        req = urllib.request.Request(quote_url(url), headers={'User-Agent': UA})
        with urllib.request.urlopen(req, timeout=30) as r:
            doc = json.loads(r.read().decode('utf-8'))
    except (urllib.error.HTTPError, urllib.error.URLError, OSError, ValueError) as e:
        return {'error': '%s: %s' % (type(e).__name__, e), 'source_url': url}
    doc['_read_at_utc'] = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(doc, f, ensure_ascii=False)
    return doc


def same_kickoff_utc(source_start, row_kickoff_utc):
    """True when a source's own kickoff, in its own offset, is the same instant as the row's UTC kickoff."""
    try:
        start = datetime.datetime.fromisoformat(str(source_start))
        row = datetime.datetime.fromisoformat(str(row_kickoff_utc).replace('Z', '+00:00'))
    except (TypeError, ValueError):
        return False
    if start.tzinfo is None:
        return False
    return start.astimezone(datetime.timezone.utc) == row.astimezone(datetime.timezone.utc)


def provenance_365_id(doc):
    """The 365 game id an already published value on this row was read from, if it names one.

    A row that states a venue, a referee or a round read from the 365 game carries that game's id in the value's
    own provenance. The resolver's file is the first place to look for an id and not the only one: when a fixture
    drops out of it, the id the row was proved against is still on the row, and it is the id the value came from.
    """
    if not isinstance(doc, dict):
        return None
    for block in ('venue', 'referee', 'round'):
        b = doc.get(block)
        if not isinstance(b, dict):
            continue
        urls = []
        for info in (b.get('provenance') or {}).values():
            if isinstance(info, dict) and info.get('source_url'):
                urls.append(str(info['source_url']))
        for src in (b.get('sources') or []):
            if isinstance(src, dict) and src.get('source_url'):
                urls.append(str(src['source_url']))
        for url in urls:
            if 'web/game' not in url:
                continue
            found = re.search(r'[?&]gameId=(\d+)', url)
            if found:
                return int(found.group(1))
    return None


def id_for_read(rec, g365_ids, prev_doc=None):
    """The 365 game id this build may read for a fixture, and where it came from.

    The resolver's file answers first. A fixture it has since dropped falls back to the id its own published
    values name, because that id was proved by an earlier read. `fill_from_365` refuses a game whose competitors
    are not this fixture, so neither source of an id can put another match's ground on the row.
    """
    fid = pick(g365_ids, rec)
    if isinstance(fid, int):
        return fid, 'resolver'
    pid = provenance_365_id(prev_doc)
    if pid:
        return pid, 'provenance'
    return None, None


# The absence sentences this build derives without reading the game: each says the resolver proved no 365 fixture
# for this match, which is a fact about this cycle's resolver file and not an answer from the source. They are the
# sentences that may be recomputed every cycle - a read's own sentence (read_failed, not_played_yet, the game naming
# another fixture) is an answer and is left as the read wrote it.
PLAYER_STATS_DERIVED_REASON_PREFIXES = (
    'outside_resolver_days:',
    'no_365_id:',
)


def player_stats_reason_is_derived(reason):
    """Whether this absence sentence came from the resolver's file rather than from a read of the game."""
    return str(reason or '').startswith(PLAYER_STATS_DERIVED_REASON_PREFIXES)


def needs_365(doc, prev_doc=None):
    """Whether this row should read its 365 game.

    Not only when a whole block is missing: a block can be present and still lack a path the row published
    (`referee.name_latin` on a row whose rebuilt referee carries only a name in Arabic). The 365 game states that
    path, and a row that publishes a value no read restated is a row that stops for want of a read, not for want
    of a source.
    """
    for block in ('venue', 'referee', 'round'):
        if not doc.get(block):
            return True
    # 2026-12-11 (parent): the per-player numbers travel in the same 365 read as the venue and the referee, and
    # this asked only about those three blocks - so a finished row with a complete header never asked, and 554 of
    # them published no player block and no reason for its absence. A finished match that carries no numbers is a
    # row with something to ask for.
    # 2026-12-11 (parent): a finished row with no per-player block stays in the queue until it has one, whatever
    # sentence its `absent` map carries. That sentence is this build's account of this cycle's resolver, not an
    # answer from the source: a row the resolver proves a game for next week would otherwise keep saying "no
    # source" for good, because a written reason is the only thing the header check looks at once the header is
    # complete. So the sentence is recomputed every cycle and the row leaves only when a block lands. Asking costs
    # no read of its own: a finished game's 365 reply is cached as final (`game_365_is_final`), so the second look
    # is served from disk.
    if str(doc.get('status') or '') == 'finished' and not doc.get('player_stats'):
        return True
    if not isinstance(prev_doc, dict):
        return False
    was = field_values(prev_doc) or {}
    now = field_values(doc) or {}
    for path in was:
        if str(path).split('.')[0] in ('venue', 'referee', 'round') and path not in now:
            return True
    # A block this build carries from the row it replaces was read before that row was last written, and the row
    # then publishes a read time from an earlier cycle with nothing saying it is old. The endpoint is one call per
    # fixture, so a venue or a referee whose only read is an older 365 read is read again rather than left as the
    # one block on the row no source touched this cycle.
    last_write = str(prev_doc.get('written_at') or '')
    for block in ('venue', 'referee'):
        stamp = stamp_365(doc.get(block))
        if stamp and last_write and stamp < last_write:
            return True
    return False


def newest_read(block):
    """The newest read time any source recorded on a block, or None."""
    best = None
    node = block if isinstance(block, dict) else {}
    for group in ('provenance', 'sources'):
        entries = node.get(group)
        entries = entries.values() if isinstance(entries, dict) else (entries or [])
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            read = entry.get('read_at_utc') or entry.get('read_at')
            if isinstance(read, str) and (best is None or read > best):
                best = read
    return best


def stamp_365(block):
    """The newest read time in a block that names the 365 game endpoint, or None."""
    best = None
    for entry in ((block or {}).get('provenance') or {}).values():
        if not isinstance(entry, dict) or entry.get('source') != S_365:
            continue
        read = entry.get('read_at_utc')
        if isinstance(read, str) and (best is None or read > best):
            best = read
    return best


def round_from_365(game):
    """The round a 365 game states, as the Arabic label the screen shows.

    The round was read from `stageName` only. 365 leaves `stageName` null on a
    league game and states the round as `roundName` ("الجولة") plus `roundNum` (10), so five fixtures whose page
    the resolver had already proved published no round while the page said exactly which one it was. The label is
    those two fields joined; nothing is invented, and the note says it was composed so a reader can see it.
    """
    if not isinstance(game, dict):
        return None, None
    name = str(game.get('roundName') or '').strip()
    num = game.get('roundNum')
    if name and isinstance(num, int) and num > 0:
        return '%s %d' % (name, num), "composed from the source's roundName and roundNum"
    if name:
        return name, None
    return None, None


def fill_from_365(doc, game, game_id, restate=False):
    """Fill only the fields no page carried, from the 365 game the resolver proved for this fixture.

    This is the source for the fixtures FotMob does not carry. It never overwrites a field another source
    stated, and it checks the game's own two competitor names against the row first: a stale id cannot put
    another match's stadium here, and a refusal says so instead of writing nothing quietly.
    """
    if not isinstance(game, dict) or game.get('error') or not isinstance(game.get('game'), dict):
        return
    g = game['game']
    home = ((g.get('homeCompetitor') or {}).get('name') or '')
    away = ((g.get('awayCompetitor') or {}).get('name') or '')
    url = GAME_365_URL % game_id
    read = game.get('_read_at_utc')
    home_ok = name_close(home, doc.get('home_ar'))
    away_ok = name_close(away, doc.get('away_ar'))
    if not (home_ok and away_ok):
        # 365 spells a club its own way ("منتخب السويس بتروجت" for
        # "السويس بتروجيت"), and the similarity gate refused a game the resolver had already proved. A club cannot
        # play two matches at the same instant, so one competitor matching exactly at the row's own kickoff names
        # the same fixture; the other side's spelling is the source's and is kept on the row rather than dropped.
        if same_kickoff_utc(g.get('startTime'), doc.get('kickoff_utc')) and (home_ok or away_ok):
            doc['identity_365'] = {
                'rule': 'the same kickoff and one competitor matching exactly name the same fixture, because a club '
                        'cannot play two matches at the same instant',
                'start_time': g.get('startTime'), 'home_365': home, 'away_365': away,
                'source': S_365, 'source_url': url, 'read_at_utc': read}
        else:
            doc.setdefault('absent', {})['venue_365'] = (
                'the 365 game names %s x %s, not this fixture' % (home, away))
            return
    absent = doc.setdefault('absent', {})
    if not doc.get('round'):
        _label, _note = round_from_365(g) if not g.get('stageName') else (g['stageName'], None)
        if _label:
            doc['round'] = {'value': _label, **pv(S_365, url, read)}
            if _note:
                doc['round']['note'] = _note
            if g.get('groupName'):
                doc['round']['group'] = g['groupName']
            absent.pop('round', None)
    ven = g.get('venue') or {}
    # A venue this row already holds from this same game is not another source's value: it is an older read of
    # the same endpoint, and when the id came off the row's own provenance the point of reading it again is to
    # restate the ground with this cycle's stamp instead of publishing the last one forever. A venue any other
    # source stated is left alone.
    _own_365 = any(isinstance(_i, dict) and str(_i.get('source_url') or '') == url
                   for _i in ((doc.get('venue') or {}).get('provenance') or {}).values())
    if ven.get('name') and (not doc.get('venue') or (restate and _own_365)):
        v = {'name_latin': None, 'name_ar': ven.get('name'), 'name_ar_source': 'source',
             'city': None, 'country': None, 'capacity': ven.get('capacity'),
             'provenance': {'name_ar': pv(S_365, url, read), 'capacity': pv(S_365, url, read)},
             'sources': [{'source': S_365, 'source_url': url, 'read_at_utc': read}]}
        if ven.get('countryCode'):
            v['country_code'] = ven['countryCode']
            v['provenance']['country_code'] = pv(S_365, url, read)
        doc['venue'] = v
        absent.pop('venue', None)
        # A removal an earlier build recorded for this field is about a read that found nothing. This read found
        # the ground, so the record goes with the reason it replaced.
        if isinstance(doc.get('absent_dropped'), dict):
            doc['absent_dropped'].pop('venue', None)
            if not doc['absent_dropped']:
                doc.pop('absent_dropped', None)
        absent['venue.name_latin'] = 'the source carries an Arabic name and a url slug only, no Latin name'
        absent['venue.city'] = 'the source gives a country id and code, not the city'
    offs = [o for o in (g.get('officials') or []) if str(o.get('name') or '').strip()]
    if offs:
        # 365 answers in the language of the request, and for a fixture near
        # kickoff it states the referee in Arabic under `officials`. The name was written into `name_latin`
        # whatever script it was in, with the fixed sentence "the source gives the referee in Latin script only"
        # beside it - a value in the wrong field and a sentence that was not true. The script decides the field
        # now, the sentence says what the source actually did, and a block another source already opened is
        # filled field by field instead of being skipped whole.
        name = str(offs[0]['name']).strip()
        blk = doc.get('referee')
        if not isinstance(blk, dict):
            blk = {}
            doc['referee'] = blk
        prov = dict(blk.get('provenance') or {})
        if not (blk.get('sources') or []):
            blk['sources'] = [{'source': S_365, 'source_url': url, 'read_at_utc': read}]
        if ARABIC_TEXT.search(name):
            if not blk.get('name_ar'):
                blk['name_ar'] = name
                blk['name_ar_source'] = 'source'
                prov['name_ar'] = pv(S_365, url, read)
                absent.pop('referee.name_ar', None)
            # The source states the referee in Arabic and no Latin spelling, so `name_latin` stays empty and says
            # why. The screen reads the Arabic field when it is the only one stated; a copy of the Arabic text
            # under a Latin field name is a value claiming a script it is not written in.
            if not blk.get('name_latin'):
                blk['name_latin'] = None
                blk.pop('name_latin_script', None)
                absent['referee.name_latin'] = ('the source states the referee in Arabic only; '
                                                'no Latin spelling is invented')
        else:
            if not blk.get('name_latin'):
                blk['name_latin'] = name
                prov['name_latin'] = pv(S_365, url, read)
                absent.pop('referee.name_latin', None)
            if not blk.get('name_ar'):
                blk['name_ar'] = None
                blk['name_ar_source'] = 'missing'
                absent['referee.name_ar'] = ('the source gives the referee in Latin script only; '
                                             'no Arabic name is invented')
        if prov:
            blk['provenance'] = prov
        # 2026-12-15 10:34 Cairo (parent): the same official this read just looked at is the Arabic name the row was
        # missing and the Latin spelling a publishable source can carry (`nameForURL`). One rule, one test, and it
        # writes the reason when neither field yields an Arabic name.
        referee_names_ar.settle(doc, offs[0], url, read)
        absent.pop('referee', None)
        if isinstance(doc.get('absent_dropped'), dict):
            doc['absent_dropped'].pop('referee', None)
            if not doc['absent_dropped']:
                doc.pop('absent_dropped', None)
    if g.get('statusText'):
        # `status_365` is not written any more. It was built here, shipped in every
        # match file and read by nothing - not the app, not match_center, not match_stats, not channels_frequencies -
        # and its absence froze 11 rows that had read the same fixture from another source. A field nobody reads is
        # not a field; the centre's `status` below is the one the screen draws.
        if not doc.get('status'):
            doc['status'] = g['statusText']



def parse_match_page(html):
    """What the page states about this match, read from its own __NEXT_DATA__ and nothing inferred.

    The /api/matchDetails endpoint answers 404/401, so the page's embedded JSON is the source. Three facts are
    taken and the rest of the page is ignored: the ground, the referee and the coach of each side.
    """
    i = str(html or '').find('__NEXT_DATA__')
    if i < 0:
        return {'error': 'the page carries no __NEXT_DATA__'}
    j = str(html).find('>', i) + 1
    try:
        doc, _end = json.JSONDecoder().raw_decode(str(html)[j:])
    except ValueError as e:
        return {'error': 'the page JSON does not parse: %s' % e}
    content = ((doc.get('props') or {}).get('pageProps') or {}).get('content') or {}
    box = ((content.get('matchFacts') or {}).get('infoBox') or {})
    stadium = box.get('Stadium')
    referee = box.get('Referee') or {}
    lineup = content.get('lineup') or {}

    def coach(side):
        team = (lineup.get(side) or {}) if isinstance(lineup, dict) else {}
        c = team.get('coach') if isinstance(team, dict) else None
        if not isinstance(c, dict):
            return None
        return c.get('name') or ((c.get('nameField') or {}).get('name')) or None

    # Owner 2026-12-18 (parent 02:46): the ratings and the numbers beside the names are content on the screen, and a
    # truthful reason is not a substitute for them. Both live on this same page and were read and thrown away:
    # `lineup.homeTeam.rating` is the club rating (7.1 / 6.8 on the page read at 02:47Z) and every player carries
    # `performance.rating` (7.35 for the first starter). Measured on that page: 22 starters + 16 subs, 38 ratings.
    ratings = {'home': {}, 'away': {}}
    team_rating = {}
    for side, key in (('home', 'homeTeam'), ('away', 'awayTeam')):
        team = (lineup.get(key) or {}) if isinstance(lineup, dict) else {}
        if not isinstance(team, dict):
            team = {}
        if isinstance(team.get('rating'), (int, float)):
            team_rating[side] = float(team['rating'])
        for pl in list(team.get('starters') or []) + list(team.get('subs') or []):
            if not isinstance(pl, dict):
                continue
            r = ((pl.get('performance') or {}).get('rating'))
            if not isinstance(r, (int, float)):
                continue
            if pl.get('id'):
                ratings[side]['id:%s' % pl['id']] = float(r)
            if pl.get('name'):
                ratings[side]['name:%s' % pl['name']] = float(r)
    return {'stadium': (stadium or {}).get('name') if isinstance(stadium, dict) else stadium,
            'referee': (referee.get('text') or None),
            # the page states which match it is about: its own kickoff. Kept so a read can be checked against the
            # fixture before a value from it is published (the unread-fixture attempt path)
            'kickoff_utc': ((box.get('Match Date') or {}).get('utcTime') or None),
            'team_rating': team_rating, 'player_ratings': ratings,
            'coach_home': coach('homeTeam'), 'coach_away': coach('awayTeam')}


def _h2h_split_index():
    """{match_key: fixture} from match_h2h.json, read once per process.

    2026-12-12 (parent, from the details design): the app downloads match_h2h.json - 1.3 MB - to draw three
    numbers and six rows for one match, while it already downloads match_details/<key>.json (15 kB) for that same
    match. The split the page states is three numbers; carrying it on the per-match file means the app never has to
    ask for the whole table. match_h2h.json stays where it is: the app keeps reading it until the details file is
    known to carry everything.
    """
    global _H2H_SPLIT
    try:
        return _H2H_SPLIT
    except NameError:
        pass
    _H2H_SPLIT = {}
    try:
        with open(os.path.join(ROOT, 'match_h2h.json'), encoding='utf-8') as fh:
            for fx in (json.load(fh) or {}).get('fixtures') or []:
                k = fx.get('match_key')
                if k:
                    _H2H_SPLIT[k] = fx
    except (OSError, ValueError):
        _H2H_SPLIT = {}
    return _H2H_SPLIT


def _attach_h2h_split(doc):
    """Put the split the page states on the per-match file, inside the h2h block the page block already owns."""
    fx = _h2h_split_index().get(doc.get('match_key'))
    if not fx or not fx.get('split'):
        return doc
    block = doc.get('h2h')
    if not isinstance(block, dict):
        block = doc['h2h'] = {}
    block['split'] = fx['split']
    block['list_count'] = fx['split'].get('list_count')
    if block['list_count'] is None:
        block['list_count'] = len(fx.get('matches') or [])
    block['split_source'] = 'match_h2h.json'
    block['split_read_at_utc'] = fx.get('read_at_utc')
    return doc


def match_page(fotmob_id, refresh=False):
    """One FotMob match page, parsed from its own JSON and cached on disk like the 365 game read.

    Why this page and not the team page: the team page answers "who coaches this team now", which is the right
    answer for a fixture still to come and the wrong one for a match played three weeks ago. Only the page about
    the match itself knows who was in charge that day, which ground it was played at and who refereed it.
    """
    # Owner 2026-12-15 11:38 Cairo (parent): this refusal was written as a literal on 2026-12-11, when the build
    # believed FotMob was excluded. The user's own rule (13 Dec 00:13) authorises every source and `publish_guard.py`
    # has carried `BANNED_HOSTS = ()` since, so the page is read again - a refusal kept after the policy changed is
    # a source the build cannot use for a reason nobody holds any more.
    path = os.path.join(ROOT, MATCH_PAGE_CACHE, 'page_%s.json' % fotmob_id)
    if not refresh and os.path.exists(path):
        try:
            with open(path, encoding='utf-8') as f:
                return json.load(f)
        except (OSError, ValueError):
            pass
    url = MATCH_PAGE_URL % fotmob_id
    if read_budget_spent():
        return {'error': 'read_budget_exhausted: the read phase used its %d seconds' % READ_BUDGET_SEC,
                'source_url': url}
    try:
        req = urllib.request.Request(quote_url(url), headers={'User-Agent': UA, 'Accept-Language': 'ar,en'})
        with urllib.request.urlopen(req, timeout=30) as r:
            html = r.read().decode('utf-8', 'replace')
    except (urllib.error.HTTPError, urllib.error.URLError, OSError, ValueError) as e:
        return {'error': '%s: %s' % (type(e).__name__, e), 'source_url': url}
    doc = parse_match_page(html)
    doc['source_url'] = url
    if doc.get('error'):
        return doc
    doc['read_at_utc'] = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
    _attach_h2h_split(doc)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(doc, f, ensure_ascii=False)
    return doc


def ratings_wanted(doc):
    """Whether this row still needs a page read for the club rating or the numbers beside the names.

    Owner 2026-12-18 (parent 03:46): the centre lane runs this builder inside its own job, whose ceiling is 25
    minutes, and it lost the push race on every attempt once these reads were added - #3728 stopped after 4 attempts,
    #3729 after 5, while #3727 (before this read) published. A page read per finished row is the details lane's work,
    with its own 900 s read budget; the centre lane says MATCH_DETAILS_RATINGS=0 and keeps its rebuild short.
    """
    if os.environ.get('MATCH_DETAILS_RATINGS') == '0':
        return False
    if not isinstance(doc.get('team_rating'), dict) or not doc.get('team_rating'):
        return True
    for side in ('home', 'away'):
        for st in (((doc.get('players') or {}).get(side) or {}).get('stars') or []):
            if isinstance(st, dict) and st.get('numbers') is None:
                return True
    return False


def fill_the_ratings(doc, page):
    """Put the club rating and the per-player numbers on the row from the page that states them.

    Both are on the match page and nowhere else this build reads: the 365 game carries no rating, the team page
    carries a season's average rather than this match's, and Sofascore answers 403 to every request from this host
    (measured 2026-12-18T02:47Z, twice, on both its search and its events route). So the page is the read, and a row
    whose page states no rating says so instead of publishing a zero or a guess.
    """
    if not isinstance(page, dict) or page.get('error'):
        # A read that did not come back says so on the row, in the source's own words: the reason that stood there
        # said this build reads no source that states a rating, which is a different fact from a page that timed out.
        if isinstance(page, dict) and page.get('error') and not doc.get('team_rating'):
            err = str(page['error'])
            token = 'read_budget_exhausted' if err.startswith('read_budget_exhausted') else 'source_unreachable'
            doc.setdefault('absent', {})['team_rating'] = '%s: the page that states the club rating did not come ' \
                                                         'back (%s)' % (token, err[:120])
        return doc
    url, read = page.get('source_url'), page.get('read_at_utc')
    if not url or not read:
        return doc
    if not page_is_this_fixture(doc, page):
        # a page whose own kickoff is not this fixture's is another match's rating, and the id that led here is a
        # claim about which match a page is - the page answers for itself.
        return doc
    absent = doc.setdefault('absent', {})
    block = doc.get('team_rating')
    if not isinstance(block, dict):
        block = {}
    tr = page.get('team_rating') or {}
    for side in ('home', 'away'):
        v = tr.get(side)
        if isinstance(v, (int, float)):
            block[side] = {'value': round(float(v), 2), 'source': S_FOTMOB_MATCH, 'source_url': url,
                           'read_at_utc': read}
    if block.get('home') or block.get('away'):
        doc['team_rating'] = block
        absent.pop('team_rating', None)
        absent.pop('team_rating.value', None)
    else:
        # the page was read for this fixture and states no rating: the source's answer, not a hole
        absent['team_rating'] = 'probed_empty: the page about this match states no club rating'
    ratings = page.get('player_ratings') or {}
    for side in ('home', 'away'):
        have = ratings.get(side) or {}
        blk = ((doc.get('players') or {}).get(side) or {})
        stars = blk.get('stars') or []
        for i, st in enumerate(stars):
            if not isinstance(st, dict) or st.get('numbers') is not None:
                continue
            v = have.get('id:%s' % st.get('player_id')) if st.get('player_id') else None
            if v is None:
                v = have.get('name:%s' % (st.get('name_latin') or ''))
            if not isinstance(v, (int, float)):
                continue
            st['numbers'] = round(float(v), 2)
            st['numbers_source'] = pv(S_FOTMOB_MATCH, url, read)
            absent.pop('players.%s.stars.%d.numbers' % (side, i), None)
        if stars and all(isinstance(st, dict) and st.get('numbers') is not None for st in stars):
            blk.pop('numbers_absent', None)
    return doc


def page_is_this_fixture(rec, page):
    """Whether a match page states this fixture's own kickoff, so a value from it belongs on this row.

    A FotMob id is a claim about which match a page is. The id map's `verified` stamp is that claim written once,
    and this night has already shown what a stamp that is never re-checked does. The page carries its own kickoff,
    so the read answers for itself: a page whose stated kickoff is not this fixture's minute is not this fixture.
    """
    kick = str((rec or {}).get('kickoff_utc') or '')
    got = str((page or {}).get('kickoff_utc') or '')
    if len(kick) < 16 or len(got) < 16:
        return False
    return kick[:16] == got[:16]


def lineup_page(lu):
    """The match-page facts a lineup file already holds, in the shape fill_from_match_page reads.

    The lineup file is a read of the same page, so it answers the same questions and the build does not fetch a
    page it has already read.
    """
    lu = lu or {}
    ref = lu.get('referee') or {}

    def coach(side):
        c = ((lu.get(side) or {}).get('coach') or {})
        return c.get('name_latin') or c.get('name') or None

    return {'source_url': lu.get('source_url'), 'read_at_utc': lu.get('read_at_utc'),
            'stadium': (lu.get('venue') or {}).get('name'),
            'referee': ref.get('name_latin') or ref.get('name'),
            'coach_home': coach('home'), 'coach_away': coach('away')}


def proven_id_readable(g365_row, fotmob_row):
    """Whether a fixture carries an id the resolver proved, which is a page this build can read.

    The index's population is the fixtures something has been read for, and an id the
    resolver proved is something to read - not a placeholder. A fixture carrying one used to fall into `unread`
    and never get a file at all, so a match sat on the card with an empty screen behind it while the id that
    answers it was on disk the whole time.
    """
    if isinstance(g365_row, int):
        return True
    return (isinstance(fotmob_row, dict) and fotmob_row.get('status') in ('verified', 'found')
            and str(fotmob_row.get('fotmob_id') or '').isdigit())


def id_proved_but_unread(rec, g365, fotmob_map, mk, attempt):
    """Whether this fixture had a page to read and this build still read nothing for it.

    Proving an id and then not reading it is the defect the
    `proved id but unread` counter exists for. `proven_id_readable` says the fixture had a page;
    `attempt` is what the read came back with. Both facts, one answer.
    The case does not occur on today's data, so the counter reads 0
    on every build. It is a function rather than three lines inside the row loop so a test can enter
    the case artificially and watch the counter move, which is the only thing that tells a real 0
    apart from a counter that never runs.
    """
    if attempt is not None:
        return False
    return proven_id_readable(pick(g365, rec), fotmob_map.get(mk))


def report_id_proved_unread(id_proved_unread, unread, out=None):
    """Print the `proved id but unread` line on every build, at 0 as well.

    The line used to sit inside `if id_proved_unread:`, so a real
    zero and a counter that never ran produced the same log - nothing. That is the defect named in
    `publish_integrity.py:64-68` (green by construction), in a counter built to catch a defect.
    """
    print('proved id but unread: %d of %d unread%s'
          % (len(id_proved_unread), unread,
             (' (%s)' % ', '.join(sorted(id_proved_unread)[:5])) if id_proved_unread else ''),
          file=out or sys.stdout)


def fill_from_match_page(doc, page, ground_only=False, coach_if_missing=False):
    """Fill what a page about this match states, and label the coach route.

    Called for a fixture already played, where this match's lineup is the only source that knows who was in
    charge that day. A field the row already states is kept, except the coach: a played fixture re-derives him
    here, and the name this replaces stays on the record under `superseded` with its own source rather than
    being deleted. A field the page does not carry says probed_empty, because the page that owns it has now been
    read for this fixture.

    Ground_only is the same read for a fixture still to come. It takes the ground and
    the referee and leaves the coach alone, because for a fixture still to come the coach is the team overview
    page's answer and this read must not churn that route.
    Coach_if_missing is the exception, and
    `details-proven-id-recut-875e9ff0.patch` is the file that exposed it. The second cycle loses the coach when a
    ground_only page is the row's only coach source: the row is rebuilt with no coach the previous build
    published, the stop rule holds the whole row for a field this read could have restated, and the index pass
    that sets `has` false for any field the row's absent map explains as missing then counts the coach as gone -
    coaches present 416 -> 408 on the second build of a cold cache, eight not_started rows with a proved id - so
    the coverage guard refuses the write. The coach is taken from this page only for a side the row states none
    for; a value the row already carries is never replaced by this read.
    """
    if not isinstance(page, dict) or page.get('error'):
        return doc
    url, read = page.get('source_url'), page.get('read_at_utc')
    if not url or not read:
        return doc
    absent = doc.setdefault('absent', {})
    if not doc.get('venue') and page.get('stadium'):
        doc['venue'] = {'name_latin': page['stadium'], 'name_ar': None, 'name_ar_source': 'missing',
                        'provenance': {'name_latin': pv(S_FOTMOB_MATCH, url, read)},
                        'sources': [{'source': S_FOTMOB_MATCH, 'source_url': url, 'read_at_utc': read}],
                        'source_kind': coach_route(MATCH_PAGE_PUBLISHER)}
        absent.pop('venue', None)
        absent['venue.name_ar'] = ('the page states the ground in Latin script only; no Arabic name is invented')
    if not doc.get('referee') and page.get('referee'):
        doc['referee'] = {'name_ar': None, 'name_ar_source': 'missing', 'name_latin': page['referee'],
                          'provenance': {'name_latin': pv(S_FOTMOB_MATCH, url, read)},
                          'sources': [{'source': S_FOTMOB_MATCH, 'source_url': url, 'read_at_utc': read}]}
        absent.pop('referee', None)
        absent['referee.name_ar'] = ('the page gives the referee in Latin script only; no Arabic name is invented')
    for side, name in (() if ground_only and not coach_if_missing
                       else (('home', page.get('coach_home')), ('away', page.get('coach_away')))):
        if not name:
            continue
        if coach_if_missing and (doc.get('coaches') or {}).get(side):
            # the row states a coach for this side, so this read has nothing to add and does not churn the route
            continue
        block = dict((doc.get('coaches') or {}).get(side) or {})
        old = block.get('name_latin')
        if old and not same_name(old, name):
            block['superseded'] = {'source_kind': block.get('source_kind') or ROUTE_TEAM_OVERVIEW,
                                   'name_latin': old,
                                   'provenance': (block.get('provenance') or {}).get('name_latin')}
        block['name_latin'] = name
        block.setdefault('provenance', {})['name_latin'] = pv(S_FOTMOB_MATCH, url, read)
        block.setdefault('sources', []).append({'source': S_FOTMOB_MATCH, 'source_url': url,
                                                'read_at_utc': read})
        block['source_kind'] = coach_route(MATCH_PAGE_PUBLISHER)
        if not block.get('name_ar'):
            block['name_ar'] = None
            block['name_ar_source'] = block.get('name_ar_source') or 'missing'
            absent['coaches.%s.name_ar' % side] = ('the match page names the coach in Latin script only; '
                                                   'no Arabic name is invented')
        doc.setdefault('coaches', {})[side] = block
        absent.pop('coaches', None)
    for fname in (('venue', 'referee') if ground_only and not coach_if_missing
                  else ('venue', 'referee', 'coaches')):
        if not doc.get(fname):
            absent[fname] = 'probed_empty'
    return doc


def played(rec):
    """Whether this fixture has been played, so statistics can exist for it at all.

    The return leg of a tie was published with has.stats true while it was still
    not_started, because the played match's row is filed under the return leg's key.
    """
    return (rec or {}).get('status') in ('finished', 'live')


def stats_for(rec, stats, key_map, mk):
    """(block, filed_under): this fixture's statistics, and the key the row was actually filed under.

    A row is read only when its key is this fixture's key, this fixture's legacy key, or an alias of this
    fixture that key_map points at. A key_map alias is followed only when it starts on one of this row's own
    keys, so a fixture can never pick up another fixture's row by being the target of somebody else's alias.
    A fixture that has not been played has no statistics, whatever a row filed under its key says.
    """
    if not played(rec):
        return None, None
    own_key, row = pick_keyed(stats, rec)
    if row and same_fixture_key(rec, own_key):
        block = stats_block(row)
        if block:
            return block, own_key
    for alt in (app_stats_key(rec), canon_stat_key(rec)):
        if alt and same_fixture_key(rec, alt):
            block = stats_block(stats.get(alt) or {})
            if block:
                return block, alt
    for k in [rec.get('match_key')] + [x for x in (rec.get('legacy_keys') or []) if x]:
        target = (key_map or {}).get(k)
        if target and target in stats:
            block = stats_block(stats[target] or {})
            if block:
                return block, target
    return None, None


def stamp_source_keys(doc, keys):
    """Record, beside every value, the key of the page that stated it - not only the page's url.

    Stats_filed_under was the right idea and it was only on statistics. A url says
    where a value was read; the key says which fixture the page was filed under, and that is the fact that was
    missing when another match's coach reached a row.
    """
    def walk(node):
        if isinstance(node, dict):
            if 'source' in node and ('read_at_utc' in node or 'source_url' in node):
                src = node.get('source')
                if not node.get('source_key') and keys.get(src):
                    node['source_key'] = keys[src]
                return
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)
    walk(doc)
    return doc


def foreign_fields(doc, rec):
    """Fields whose every provenance entry names a key that is not this fixture's.

    A field with no recorded key is not listed: "the source is not recorded" is not "the value is wrong".
    """
    found = {}

    def walk(node, top):
        if isinstance(node, dict):
            if 'source' in node and ('read_at_utc' in node or 'source_url' in node):
                k = node.get('source_key')
                if k:
                    found.setdefault(top, []).append(k)
                return
            for kk, vv in node.items():
                walk(vv, top or kk)
        elif isinstance(node, list):
            for vv in node:
                walk(vv, top)

    for field in ('venue', 'referee', 'round', 'coaches', 'form', 'h2h', 'stats', 'goals'):
        if isinstance(doc.get(field), dict):
            walk(doc[field], field)
    out = []
    for field, keys in found.items():
        keys = sorted({k for k in keys if k})
        if keys and all(not same_fixture_key(rec, k) for k in keys):
            out.append({'source': field, 'key': ', '.join(keys),
                        'reason': 'every value in this field came from a page filed under another fixture key; '
                                  'a value born for one match is not shown on another'})
    return out


def name_the_unwitnessed_removal(absent_eff, kept_row, doc, prev_published, reads=None):
    """Rename a `probed_empty` to `removed_unwitnessed` only where a value was really there to remove.

    `probed_empty` says a page was read for this fixture and did not carry the field: nothing was published, so
    nothing left the file. `removed_unwitnessed` says the published document carried a value this build cannot
    restate - a different fact, and the one a reader acts on, because it sends them looking for the value that
    went. This pass renamed every `probed_empty` with no value behind it, so a row that never had a referee said
    its referee had been removed. Measured on the served set at 2026-12-10T23:27:53Z: 53 upcoming fixtures carried
    `removed_unwitnessed` for `referee` with `has.referee` false and no referee block in any of their last 25
    revisions, and the centre's own row for the first of them says the referee was never read.

    The rename now needs the previous published document to have carried the field. Everything else keeps the
    state the source left, which is the state a reader can act on.
    """
    prev_published = prev_published or {}
    # An inherited `removed_unwitnessed` on a row whose published document never carried the field names a removal
    # that never happened. It goes back to a state that is true of this fixture: a page was read this cycle and did
    # not carry it (`probed_empty`), or no page that states it was read (`not_probed`).
    for _f, _st in sorted((absent_eff or {}).items()):
        if _st != 'removed_unwitnessed':
            continue
        _head = str(_f).split('.')[0]
        if (kept_row or {}).get(_head) or (doc or {}).get(_head) or prev_published.get(_head):
            continue
        absent_eff[_f] = 'probed_empty' if reads else 'not_probed'
    out = sorted(f for f, st in (absent_eff or {}).items()
                 if st == 'probed_empty'
                 and not (kept_row or {}).get(str(f).split('.')[0])
                 and not (doc or {}).get(str(f).split('.')[0])
                 and prev_published.get(str(f).split('.')[0]))
    for _f in out:
        # A 0-0 fixture has no goal list to publish - there were no goals. Calling that `removed_unwitnessed`
        # says a field left the file, on a match where the field could never have had anything in it.
        if str(_f).split('.')[0] == 'goals' and goals_wanted((kept_row or {}).get('score')
                                                            or (doc or {}).get('score')) == (0, 0):
            absent_eff[_f] = 'no_goals_in_a_0_0'
            continue
        absent_eff[_f] = 'removed_unwitnessed'
    return out


def stop_reason(field, absent, reads):
    """What happened to one stopped field, in words rather than the field's own name.

    `reasons: {referee.country: null}` is not a reason, it is the field name repeated,
    and a stop that says "null is null" is the silent drop in another costume. The reason names the sources this
    cycle did read and what they did or did not state.
    """
    owner = str(field).split('.')[0]
    state = (absent or {}).get(owner)
    read_txt = ', '.join(reads) if reads else 'no source at all'
    if state == 'no_source':
        return 'no source can state %s for this fixture this cycle (read: %s)' % (field, read_txt)
    if state == 'removed_unwitnessed':
        return ('an earlier build published %s; no page read this cycle states it (read: %s), and this build '
                'did not witness the removal' % (field, read_txt))
    if state in ('no_fotmob_team_id', 'no_team_id'):
        return ('no FotMob team id is recorded for either side of this fixture, so no page can state %s' % field)
    if state == 'no_team_page':
        return ('the team page that states %s has not been fetched for either side of this fixture (read: %s)'
                % (field, read_txt))
    if state == 'team_page_without_form':
        return 'the team page was read this cycle and carries no %s (read: %s)' % (field, read_txt)
    if state == 'photo_without_a_name':
        return ('the coaches block for this fixture carries a photograph and no name in either script, and a '
                'photograph is not a coach a screen can print')
    if state == 'probed_empty':
        return 'the page that states %s was read this cycle and did not carry it (read: %s)' % (field, read_txt)
    if state == 'not_probed':
        return 'no page that states %s was read this cycle (read: %s)' % (field, read_txt)
    return ('this build rebuilt %s and had no value at this path; the sources read this cycle (%s) do not state '
            'it' % (owner, read_txt))


NO_KICKOFF = 'no_kickoff'


def name_the_no_kickoff_reason(doc):
    """A fixture with no kickoff time says so, instead of saying "we did not ask".

    Owner 2026-12-12 (parent): `not_probed` says "we did not ask" while the truth on a fixture the centre lists with
    no kickoff is "there is no time to ask on". Measured on the served tree at `736eeb8c7`: 14 of the 460
    `not_started` rows carry no `kickoff_utc`, and 9 of them carried `venue: not_probed` - all 9 with no kickoff.
    The word is ours and gives no reason; `no_kickoff` is a fact about the row a reader can act on.

    Every affected field is renamed, not only venue: a fixture with no time is not read for any of them. A field
    already carrying a reason is not touched - `not_read_this_cycle` is true of a row the lane has not reached, and
    renaming it would hide a scheduling fact behind a data one.

    Returns the number of fields renamed.
    """
    if not isinstance(doc, dict):
        return 0
    if str(doc.get('kickoff_utc') or '').strip() not in ('', 'NA'):
        return 0
    absent = doc.get('absent')
    if not isinstance(absent, dict):
        return 0
    renamed = 0
    for field, state in list(absent.items()):
        if state == 'not_probed':
            absent[field] = NO_KICKOFF
            renamed += 1
    return renamed


NOT_IN_CENTRE = 'not_in_centre'
READ_ACT_WORDS = ('not_probed', 'not_read_this_cycle', 'not_read', 'read_budget_exhausted')


def mark_index_rows_the_centre_does_not_carry(index_matches, centre_keys):
    """A fixture match_center.json does not carry says so, instead of saying a page was not read.

    Owner 2026-12-12 (parent): 257 of the 1,063 rows in the served index have no row in the centre, and all 257 are
    in 46 competitions the centre does not carry at all - zero of them are in the 26 it does. The details feed reads
    `match_center.json` for every fixture it describes, so a row with no centre row is not a read that was missed:
    it is a fixture the app never shows (the app reads the centre). `not_read_this_cycle` on such a row says a page
    will be read for it, which is false, and it hides a coverage decision inside a scheduling word.

    **This runs on the INDEX, not on the built documents.** The first version of this fix was called inside the
    finished-documents loop, which walks `docs` - and `docs` only holds fixtures this build rebuilt or carried for a
    centre row. The 257 rows are exactly the ones the centre does not carry, so the loop never reached them and the
    build printed `not_in_centre: 0 absent field(s) renamed` on the served tree. The index is the one place every
    published row passes through, rebuilt or carried, so the mark is written here.

    Returns (rows marked, fields renamed).
    """
    centre = set(str(k) for k in (centre_keys or ()) if k)
    rows = fields = 0
    for mk, row in (index_matches or {}).items():
        if not isinstance(row, dict) or str(mk) in centre:
            continue
        absent = row.get('absent')
        touched = 0
        if isinstance(absent, dict):
            for field, state in list(absent.items()):
                if state in READ_ACT_WORDS:
                    absent[field] = NOT_IN_CENTRE
                    touched += 1
        row['centre_state'] = NOT_IN_CENTRE
        rows += 1
        fields += touched
    return rows, fields


def strip_build_stamps(doc):
    """Remove every build stamp from a finished document: `stopped.fields`, `stopped.reasons`, `absent`.

    The filter ran on the index row and left the per-match file naming
    `written_at` in `stopped.fields` on 467 of 467 documents. The index said the row was clean and the document
    it points at still named a stamp - the contradiction was moved, not fixed. Runs on the document before it is
    written, so the two cannot disagree. Returns how many names it removed.
    """
    removed = 0
    st = doc.get('stopped')
    if isinstance(st, dict):
        named = st.get('fields') or []
        kept = [f for f in named if not is_a_build_stamp(f)]
        removed += len(named) - len(kept)
        if kept:
            st['fields'] = kept
            if isinstance(st.get('reasons'), dict):
                st['reasons'] = {k: v for k, v in st['reasons'].items() if not is_a_build_stamp(k)}
        else:
            doc.pop('stopped', None)
    absent = doc.get('absent')
    if isinstance(absent, dict):
        for f in [k for k in absent if is_a_build_stamp(k)]:
            absent.pop(f)
            removed += 1
    # The gate counted 255 rows whose `dropped.fields` still names `written_at`
    # and reported each as "no state recorded" - a field the previous build published and the row cannot account
    # for. The stamp had been taken out of `stopped.fields` and `absent` and left in the third list that carries
    # field names. A stamp is never a field in any of the three.
    dropped = doc.get('dropped')
    if isinstance(dropped, dict):
        named = dropped.get('fields') or []
        kept = [f for f in named if not is_a_build_stamp(f)]
        removed += len(named) - len(kept)
        if kept:
            dropped['fields'] = kept
        else:
            doc.pop('dropped', None)
    return removed



def stale_stop_names(doc):
    """The names in a document's `stopped.fields` that this build would not stop the row for.

    A stopped row publishes the last published document, so the block that says why it stopped is the block the
    build that stopped it wrote. `is_loss` has since learned that a build mark is not a value a page states - but the
    documents that stopped for them keep the old list, because a carried document never passes a build again.
    Measured on the documents committed at 98e92d8b: one stopped document still names `first_read.why` and
    `status_365.*`, written on 2026-12-09, and the row has been frozen on that copy ever since.

    Returns the names, in the order the document lists them. Nothing is changed here.
    """
    st = (doc or {}).get('stopped')
    if not isinstance(st, dict):
        return []
    return [f for f in (st.get('fields') or []) if not is_loss(f)]


def stop_names_only_losses(doc):
    """Take out of a document's stop every name this build would not stop the row for, and say which went.

    The names are kept in `stopped_removed` with the reason, so the removal is written down where a reader of the
    file can find it: a stop that silently shrinks is the same defect as a stop that silently names nothing. A stop
    left with no name is not a stop, and the block goes with its last field.
    """
    gone = stale_stop_names(doc)
    if not gone:
        return []
    st = doc['stopped']
    keep = [f for f in st.get('fields') or [] if f not in gone]
    if keep:
        st['fields'] = keep
        if isinstance(st.get('reasons'), dict):
            st['reasons'] = {k: v for k, v in st['reasons'].items() if k in keep}
    else:
        doc.pop('stopped', None)
    doc['stopped_removed'] = dict(doc.get('stopped_removed') or {},
                                  **{f: 'not_a_loss_this_build_stops_for' for f in gone})
    return gone


NO_TOKEN_PREFIX = 'not_stated_by_sources'

# The maps whose values are reasons a reader (and the app) reads as "why this block is absent". `absent_reason` is
# deliberately not here: it holds the sentence beside a token that already exists in `absent`, so prefixing it would
# give one reason two tokens.
#
# The index's per-row `absent` maps are deliberately not here either, and this is the place that decision was made.
# They carry the same defect one artifact over - 19,401 values on the 1,063 rows served at 2026-12-11T10:28:23Z,
# 5,232 of them with no token - but the app does not read the index, it reads the documents, and prefixing them
# would turn `coverage_missing_reasons` from a diagnostic into a count: thousands of distinct sentences would
# collapse into one token, and those sentences are the diagnostic. If one vocabulary across both artifacts is ever
# wanted, it is a decision with its own measurement behind it, not a line added here.
REASON_MAPS = ('absent', 'absent_dropped', 'data_as_of_absent')


def reason_has_a_token(value):
    """True when a reason value opens with a token: one word before the first colon, or the whole value.

    The app reads the token and prints its own sentence for it. A value that opens with a sentence has no token, so
    the app has nothing to read and prints "not available" - the absence of a word, not the absence of a value.
    """
    head = str(value or '').split(':')[0].strip()
    return bool(head) and ' ' not in head


def tokenise_reason_values(doc):
    """Give every reason sentence a token, and keep the sentence exactly as it is.

    Measured over the 1,454 documents served at 2026-12-11T10:28:23Z: 30,812 of 52,499 reason values opened with a
    sentence instead of a token - "the sources read this cycle (filgoal page) do not state first_read at all" and
    its siblings. The sentence is the evidence and stays untouched; the prefix is the one word the app needs to stop
    calling a stated absence "not available". `not_stated_by_sources` says what the sentence says and nothing more.
    """
    changed = 0
    for key in REASON_MAPS:
        m = (doc or {}).get(key)
        if not isinstance(m, dict):
            continue
        for k, v in list(m.items()):
            if not isinstance(v, str) or reason_has_a_token(v):
                continue
            m[k] = '%s: %s' % (NO_TOKEN_PREFIX, v.strip())
            changed += 1
    return changed


# The two values that were never reasons: one says a path publishes a value (so nothing was removed), the other
# says a stop stopped naming a field. Both are bookkeeping about the record itself, and both were published in the
# map a reader counts reasons from - 18,471 and 313 values on the served set at 2026-12-11T10:28:23Z.
INTERNAL_STOP_MARKERS = ('the_document_publishes_a_value_at_this_path',
                         'reason_for_a_field_the_stop_does_not_name')


UNVERIFIED_SCORE_REASON = 'score_unverified'


def score_from_the_365_read(doc):
    """The score of the 365 game this document records having read, and the moment that read happened.

    Owner 2026-12-13 (parent): `drop_an_unverified_score` was right to refuse a score nobody can check, but it
    refused before asking the one source the document itself names. Measured on the served set that day: 703 of
    1,426 documents published `score: null`, and 243 of them recorded a 365 game id in `first_read.reads`; a sample
    of ten of those answered with a score ten times out of ten. The 365 game is read here through the same cached
    reader the rest of the build uses, so a fixture is read once per build and `_read_at_utc` is the moment of the
    read, never the moment of the build.

    Returns (score, why it could not be read, evidence).
    """
    first = doc.get('first_read') if isinstance(doc.get('first_read'), dict) else {}
    for r in first.get('reads') or []:
        if not isinstance(r, dict) or '365scores' not in str(r.get('source') or ''):
            continue
        gid = str(r.get('id') or '')
        if not gid.isdigit():
            continue
        game = game_365(gid)
        if not isinstance(game, dict) or game.get('error'):
            return None, 'the 365 read answered nothing: %s' % ((game or {}).get('error') if isinstance(game, dict)
                                                                else 'no reply'), None
        g = game.get('game') or {}
        h = g.get('homeCompetitor') or {}
        a = g.get('awayCompetitor') or {}
        try:
            home, away = int(float(h.get('score'))), int(float(a.get('score')))
        except (TypeError, ValueError):
            return None, 'the 365 reply states no score for game %s' % gid, None
        return ((home, away), None,
                {'url': GAME_365_URL % gid, 'read_at': game.get('_read_at_utc'), 'game_id': gid})
    return None, 'no 365 read is recorded on this document', None


def drop_an_unverified_score(doc, centre_row):
    """A score nobody can prove is not published, and the document says so instead.

    Measured on the served centre at 2026-12-11T11:03:12Z: 291 rows `sourced`, 45 `unverified`, 470 with no score.
    All 45 unverified rows are finished matches - they carry a score and name no page it was read from, which is what
    `score_source_state` means. One of them, `2026-12-10|17:45|ys:9752|ys:7758`, published 0-1 for a match the
    source it names (365scores game 4828859) ended 2-0: two goals for the home side at 34' and 90+2. A wrong score on
    the hero is the worst number this file can carry, because a reader has no way to doubt it and every other block
    on the screen is read in its light. A document with no score is a smaller problem than a document with the wrong
    one, so the value goes and the reason stays.
    """
    if not isinstance(doc, dict):
        return 0
    score = doc.get('score')
    if not isinstance(score, dict) or score.get('home') is None:
        return 0
    # A document with no centre row is a different defect (a ghost, or a fixture outside the centre's coverage) and
    # its score is not this function's to judge: 226 of the 271 rows a first pass dropped were rows the centre does
    # not carry, not rows the centre cannot prove. Only a row the centre carries and cannot back is dropped here.
    if not isinstance(centre_row, dict):
        return 0
    if centre_row.get('score_source_state') == 'sourced':
        return 0
    if score.get('verified_url'):
        return ''
    # The document names the 365 game it read. Ask it before refusing the value: a refusal that never looked is the
    # same defect as a value nobody checked.
    got, why, evidence = score_from_the_365_read(doc)
    absent = doc.get('absent')
    if not isinstance(absent, dict):
        absent = {}
        doc['absent'] = absent
    if got:
        centre = (centre_row.get('score_home'), centre_row.get('score_away'))
        if centre[0] is not None and tuple(got) != (centre[0], centre[1]):
            # Two sources state two results. The document records the disagreement and publishes the source it
            # read; it does not average them and it does not keep the number with no page behind it.
            doc.setdefault('conflicts', []).append(
                {'field': 'score',
                 'values': [{'value': [centre[0], centre[1]], 'source': 'match_center.json'},
                            {'value': [got[0], got[1]], 'source': evidence['url']}],
                 'chosen': '365scores game endpoint'})
        doc['score'] = {'home': got[0], 'away': got[1], 'source': '365scores game endpoint',
                        'side_basis': 'competitor order', 'verified_url': evidence['url'],
                        'verified_at': evidence['read_at'], 'verified_source': '365scores'}
        doc.pop('score_at_validation', None)
        absent.pop('score', None)
        return 'filled'
    doc.pop('score', None)
    doc.pop('score_at_validation', None)
    absent['score'] = ('%s: the row carries a score and names no page it was read from, so nothing can check it; '
                       'a score nobody can prove is not published%s'
                       % (UNVERIFIED_SCORE_REASON,
                          (' (%s)' % why) if why and 'no 365 read is recorded' not in why else ''))
    if why and 'no 365 read is recorded' not in why:
        absent['score_state'] = 'unverified_after_read'
    return 'dropped'


GOAL_TYPES = frozenset(('goal', 'own_goal', 'penalty', 'penalty_goal'))
"""The goal rows a score may be read from. Owner 2026-12-13 (parent): `goal`, `own_goal`, and `penalty` where the
source states a scored penalty as its own type. Everything else - `penalty_missed`, `goal_disallowed`, cards,
substitutions, and any type the source invents next - is not a goal, is not counted, and is named on the score in
`score_ignored_types` so an ignored row is visible instead of silent. Measured before this line: the document
`2026-12-10|12:30|ys:150414|ys:582739` (أبها x الرياض) carried one `penalty_missed` at 90' and published 1-0 over
the 0-0 the centre holds.
"""


# The reasons that say "this build has no goal list", which is the only case the centre may fill. A list withheld
# because it contradicts the score is not a gap, and neither is a 0-0.
GOALS_ABSENT_REASONS_THE_CENTRE_MAY_FILL = frozenset((
    'unverified_final_goals', 'scored_match_without_goal_list', 'goals_missing', 'source_does_not_cover',
    'goals_published_in_centre'))


def goals_from_the_centre(doc, centre_row):
    """The goal list the centre publishes, when this document has none and the gap is ours.

    Owner 2026-12-13 (parent): 32 finished matches carried a score and an empty goal list, and 31 of them had the
    scorers in `match_center.json` all along - the card named the scorers while the details page opened an empty
    block. A block does not close because another block's data is missing, and an empty list beside a score is the
    worst of the two: the reader cannot tell "nobody scored" from "we lost the list".

    The rows are copied from the centre with the centre's own fields, and the document says where they came from
    (`goals_source`) and why its own list was empty. Measured on the served set that day: 32 such documents, 31 of
    them filled from the centre, 1 with no scorers anywhere.

    Returns the number of rows taken.
    """
    if not isinstance(doc, dict) or doc.get('goals'):
        return 0
    if not isinstance(centre_row, dict):
        return 0
    absent = doc.get('absent') if isinstance(doc.get('absent'), dict) else {}
    reason = str(absent.get('goals') or '').split(':', 1)[0].strip()
    if reason and reason not in GOALS_ABSENT_REASONS_THE_CENTRE_MAY_FILL:
        return 0
    sc = centre_row.get('scorers')
    if not isinstance(sc, dict):
        return 0
    rows = []
    for side in ('home', 'away'):
        for s in sc.get(side) or []:
            if not isinstance(s, dict):
                continue
            kind = str(s.get('type') or 'goal')
            if kind not in ('goal', 'penalty_goal', 'own_goal'):
                continue
            name = s.get('player')
            if not name:
                continue
            rows.append({'minute': s.get('minute'), 'team': side, 'player_ar': name,
                         'player_script': name_script.script_of(name),
                         'player_photo': s.get('photo'), 'type': kind, 'assist_ar': None,
                         'assist_script': None, 'state': s.get('state'), 'source_urls': []})
    if not rows:
        return 0
    doc['goals'] = rows
    doc['goals_source'] = {
        'source': 'match_center.json',
        'why': ('this document read no goal list for the fixture and the centre publishes %d, so the list the card '
                'already draws is the one the details page draws' % len(rows)),
        'rows': len(rows), 'document_reason': reason or None}
    if isinstance(doc.get('absent'), dict):
        doc['absent'].pop('goals', None)
    if isinstance(doc.get('absent_reason'), dict):
        doc['absent_reason'].pop('goals', None)
    return len(rows)


def score_from_the_goals(doc, centre_row):
    """The score the document's own goal list states, when the row it is published under states none.

    Owner 2026-12-13 (parent): the screen closed the goals block because the score was missing, so a match whose
    score the centre withdrew as unverified drew neither the score nor the five goals the document publishes with
    their minutes and their sides. The two blocks are separate facts and neither may close the other.

    This is arithmetic on published rows, not a guess: every goal carries the side that scored it, and the count of
    a side's goals is that side's score. It is written with `score_state: from_goals` and the reason, never as
    `unverified` - `unverified` means "not known", and this is known with its source named. A goal that does not say
    which side scored it makes no score, and then the field stays empty with the reason written.

    Measured on the 806 served documents at 2026-12-13T10:04Z: 327 carry a score and all 327 agree with the centre,
    0 documents carry a score the centre lacks - so this fills a gap rather than competing with a number.

    Returns 'filled', 'incomplete' or 0.
    """
    if not isinstance(doc, dict):
        return 0
    # A fixture that has not kicked off has no goals to read a score from, whatever its document carries:
    # `apply_goals_absence` empties that list, and this line is here so the answer does not depend on which of the
    # two ran first - measured on `2027-01-05|15:00|ys:178268|ys:101745`, which turned three stray goals into 3-0
    # for a match five weeks away when this function was called on its own.
    if str(doc.get('status') or '').strip().lower() in NOT_STARTED_STATUSES:
        return 0
    score = doc.get('score')
    if isinstance(score, dict) and score.get('home') is not None:
        return 0
    if isinstance(centre_row, dict) and centre_row.get('score_home') is not None:
        return 0
    goals = [g for g in (doc.get('goals') or []) if isinstance(g, dict)]
    if not goals:
        return 0
    absent = doc.get('absent')
    if not isinstance(absent, dict):
        absent = {}
        doc['absent'] = absent
    counted, ignored = [], {}
    for g in goals:
        _type = str(g.get('type') or '').strip().lower()
        if _type in GOAL_TYPES:
            counted.append(g)
        else:
            ignored[_type or 'untyped'] = ignored.get(_type or 'untyped', 0) + 1
    sides = [str(g.get('team') or '').strip().lower() for g in counted]
    unknown = sum(1 for x in sides if x not in ('home', 'away'))
    if unknown:
        absent['score'] = ('the goal list names %d goal(s) and %d of them do not say which side scored, so no score '
                           'is read from it: a goal whose side is unknown cannot be counted for either team'
                           % (len(counted), unknown))
        absent['score_state'] = 'from_goals_incomplete'
        return 'incomplete'
    home = sum(1 for x in sides if x == 'home')
    away = sum(1 for x in sides if x == 'away')
    known = None
    known_from = None
    if isinstance(centre_row, dict):
        # `score_was` is null whenever the score did not move (owner 2026-12-15 01:31 Cairo), so a null here no
        # longer means "the centre has no score": fall back to the score the row publishes. Before this fallback a
        # row with an unchanged score read as "states no score" and its goal list was published as the only score.
        for _field in ('score_was', 'score'):
            _v = centre_row.get(_field)
            if isinstance(_v, dict) and _v.get('home') is not None and _v.get('away') is not None:
                known = (_v.get('home'), _v.get('away'))
                known_from = _field
                break
    if known is not None and tuple(known) != (home, away):
        absent['score'] = ('the goal list this document publishes names %d-%d and the score the centre %s '
                           'for this fixture is %d-%d, so the list is missing goals and no score is read from it'
                           % (home, away,
                              'last held' if known_from == 'score_was' else 'publishes',
                              known[0], known[1]))
        absent['score_state'] = 'from_goals_incomplete'
        return 'incomplete'
    if not counted and known is None:
        # Nothing in the list is a goal and nothing else states a score: the list is not evidence of a 0-0.
        absent['score'] = ('the goal list names %d row(s) and none of them is a goal (%s), and the row this document '
                           'is published under states no score either, so no score is read from it'
                           % (len(goals), ', '.join('%s x%d' % (k, v) for k, v in sorted(ignored.items()))))
        absent['score_state'] = 'from_goals_incomplete'
        return 'incomplete'
    doc['score'] = {'home': home, 'away': away, 'score_state': 'from_goals',
                    'source': 'the goal list this document publishes',
                    'side_basis': "each goal row's own side",
                    'reason': ('the row this document is published under states no score, and its own goal list '
                               'names %d-%d' % (home, away) if known is None else
                               ('the goal list this document publishes names %d-%d, the same numbers the centre '
                                'publishes for this fixture' % (home, away)))}
    if ignored:
        doc['score']['score_ignored_types'] = ignored
    absent.pop('score', None)
    absent.pop('score_state', None)
    return 'filled'


STAR_PHOTO_FROM_LINEUP = '365scores lineup row (same document, same squad, matched by the Arabic name)'


STARS_FROM_365_STATS = '365scores game endpoint, player_stats rows'
STARS_FROM_365_LINEUP = '365scores game endpoint, lineup rows'
STARS_SOURCE_UNNAMED = ('365scores published rows for this side and not one of them carries a name, so no block '
                        'is published rather than a block of unnamed rows')
STARS_SOURCE_ABSENT = ('no source carried this fixture: the block has no rows and 365scores published neither '
                       'player_stats nor a lineup for it')


def star_block_from_365(doc):
    """The star block for a fixture 365 states and the team block did not: built from the 365 rows, and named.

    Measured over the 1,454 served documents at 2026-12-11T11:32Z: 818 carry star rows and 636 carry none. Of those
    636, 42 have 365 player_stats or a lineup, and those 42 carry 1,188 rows between them - so this fills a gap in 42
    documents rather than replacing a block in the 313 that 365 could also describe. That is what it is for: the block
    a fixture gets when the source that normally carries it did not.

    Every block says which source it came from, whichever it is. A block that is always full and never says where
    anything came from is worth less than one that names its source and sometimes has nothing to show.
    """
    if not isinstance(doc, dict):
        return {'rows': 0, 'sides': 0}
    players = doc.get('players')
    if not isinstance(players, dict):
        players = {}
        doc['players'] = players
    absent = doc.get('absent')
    if not isinstance(absent, dict):
        absent = {}
        doc['absent'] = absent
    stats = doc.get('player_stats') or {}
    lineups = doc.get('lineups') or {}
    built = 0
    for side in ('home', 'away'):
        block = players.get(side)
        if not isinstance(block, dict):
            block = {}
            players[side] = block
        if block.get('stars'):
            block.setdefault('stars_source', 'team block (the source that carries this fixture normally)')
            continue
        rows, source = [], None
        for r in ((stats.get(side) or {}).get('rows') or []):
            if not isinstance(r, dict) or not r.get('name_ar'):
                continue
            # owner rule 2026-12-11 (parent): no Latin name on the screen. These rows are copied from the source,
            # which prints some athletes in Latin; the map answers how that string is written in Arabic, and a name
            # it does not hold is copied exactly as the source printed it.
            row = {'name_ar': names_guard.arabic_from_map(r['name_ar']) or r['name_ar']}
            for k in ('shirt_number', 'position_ar'):
                if r.get(k) not in (None, ''):
                    row[k] = r[k]
            numbers = {k: r[k] for k in ('goals', 'assists', 'minutes', 'shots') if isinstance(r.get(k), int)}
            if numbers:
                row['numbers'] = numbers
            rows.append(row)
        if rows:
            source = STARS_FROM_365_STATS
        else:
            for r in ((lineups.get(side) or {}).get('rows') or []):
                if not isinstance(r, dict) or not r.get('name_ar'):
                    continue
                row = {'name_ar': r['name_ar']}
                for k in ('shirt_number', 'position_ar', 'photo'):
                    if r.get(k) not in (None, ''):
                        row[k] = r[k]
                rows.append(row)
            if rows:
                source = STARS_FROM_365_LINEUP
        if rows:
            block['stars'] = rows
            block['stars_source'] = source
            built += len(rows)
        else:
            # 2026-12-14: a side 365 DID publish numbers for, with no Arabic name on any row, was told
            # "365scores published neither player_stats nor a lineup" - a sentence that is false about the source
            # and hides the one thing worth knowing: the numbers are there and the names are not. Measured on the
            # served set: one side (match_details/2026_12_10_13_00_ys_6585_ys_1068865.json, away) carries 15 stat
            # rows and not one `name_ar`. The reason says that now.
            _rows_365 = len(((stats.get(side) or {}).get('rows') or [])) + len(((lineups.get(side) or {}).get('rows') or []))
            _why = STARS_SOURCE_UNNAMED if _rows_365 else STARS_SOURCE_ABSENT
            block['stars_source'] = _why
            absent['players.%s.stars' % side] = _why
    return {'rows': built, 'sides': built}


def attach_star_photo_from_lineup(doc):
    """A star row with no portrait of its own takes the one the lineup block in the same document publishes.

    Owner 2026-12-11 11:57Z, relayed by parent: do not remove any source, there are no terms. So nothing here is
    removed and no field is stripped for having been read off a page this project used to refuse - the numbers, the
    Latin name, the country, the position and the shirt number all stay, and a row is never dropped for being thin.

    What stays from the patch this replaces is the one part that fills a gap instead of emptying one: the lineup block
    already carries portraits from imagecache.365scores.com, and a star row whose Arabic name matches a lineup row
    takes that portrait when it has none of its own. Twenty men in one squad inside one document, not four thousand
    across the repo. Two sources for a face is not a problem; a face with no source is.

    It is a no-op on the served set today - 4,390 of the 4,401 star rows already carry a face - and it is kept anyway:
    the day a row arrives without one is the day this is the only thing that fills it. A function that does nothing
    today is not dead code; it is the branch that has not fired yet.
    """
    players = (doc or {}).get('players')
    if not isinstance(players, dict):
        return 0
    portraits = {}
    for side in ('home', 'away'):
        for p in (((doc.get('lineups') or {}).get(side) or {}).get('rows') or []):
            if not isinstance(p, dict):
                continue
            name = str(p.get('name_ar') or '').strip()
            photo = str(p.get('photo') or '').strip()
            if name and photo.startswith('https://imagecache.365scores.com/'):
                portraits.setdefault(name, photo)
    if not portraits:
        return 0
    attached = 0
    for side in ('home', 'away'):
        block = players.get(side)
        if not isinstance(block, dict):
            continue
        for r in block.get('stars') or []:
            if not isinstance(r, dict) or r.get('photo'):
                continue
            name = str(r.get('name_ar') or '').strip()
            photo = portraits.get(name) if name else None
            if photo:
                r['photo'] = photo
                r['photo_source'] = STAR_PHOTO_FROM_LINEUP
                attached += 1
    return attached


def drop_banned_player_numbers(doc):
    """The numbers beside a player's name go when the page they were read off is one this project refuses.

    Measured over the 1,454 served documents at 2026-12-11T10:28:23Z: 4,401 star rows, and every one of them
    carries `value_source_banned_host: www.fotmob.com` beside a `numbers` block - the season goals, assists and
    rating that the screen prints as the match's top players. Knowing and publishing anyway is the worst version of
    this: the file records its own violation and nothing acts on it. 365scores, the source this lane is allowed to
    read, publishes no rating at all, so the honest state is that we do not have ratings and the screen says so.

    The test is the row's own marker, not the block's: measured on the served document
    `2026_12_10_17_45_ys_9752_ys_7758` at 2026-12-12, `players.home` carried the banned marker with a `rating` of
    8.02 beside a name, while `players.away` carried no marker and `numbers` read from the 365 game endpoint. A rule
    that read the block would have taken the permitted side's goals and minutes with it.
    """
    dropped = 0
    players = (doc or {}).get('players')
    if not isinstance(players, dict):
        return 0
    absent = doc.get('absent')
    if not isinstance(absent, dict):
        absent = {}
        doc['absent'] = absent
    for side in ('home', 'away'):
        block = players.get(side)
        if not isinstance(block, dict):
            continue
        rows = block.get('stars') or []
        for i, r in enumerate(rows):
            if not isinstance(r, dict):
                continue
            banned = _a_host_the_policy_forbids(r.get('value_source_banned_host'))
            if not banned or 'numbers' not in r:
                continue
            r.pop('numbers', None)
            dropped += 1
            absent['players.%s.stars.%d.numbers' % (side, i)] = (
                'not_read: the numbers beside this name were not read by this build, and the source it does read '
                'states no rating for any player')
        if rows and not any(isinstance(r, dict) and 'numbers' in r for r in rows):
            block['numbers_absent'] = ('not_read: the source this build reads publishes no rating for these '
                                       'players')
    return dropped


def drop_internal_stop_markers(doc):
    """Take the two internal markers out of `stopped_removed`, and out of the file.

    They are not reasons and they never were: `the_document_publishes_a_value_at_this_path` records that a path the
    stop named carries a value, which is the one thing a removal record must not say, and
    `reason_for_a_field_the_stop_does_not_name` records where a sentence came from instead of what it said. A reader
    who counts reasons counted both, and the app would have needed two names for facts about the file's own
    bookkeeping. Nothing is lost by dropping them: the field is not in the stop and not in the document, which is
    what a reader sees either way. New builds no longer write them; this takes out the ones already published.
    """
    sr = (doc or {}).get('stopped_removed')
    if not isinstance(sr, dict) or not sr:
        return 0
    drop = [k for k, v in sr.items() if isinstance(v, str) and v.strip() in INTERNAL_STOP_MARKERS]
    for k in drop:
        sr.pop(k, None)
    if not sr:
        doc.pop('stopped_removed', None)
    return len(drop)


def stop_reasons_explain_its_fields(doc):
    """Take out of a document's stop every reason whose field the stop does not name.

    `stopped.reasons` is built from `stopped.fields` in one line of `stopped_row`, so the two can only disagree on a
    document that stopped in an earlier build and kept its block. Measured on the documents committed at 98e92d8b:
    230 of the 269 stopped documents carry a reason for a path their stop does not name - `status_365` on 232
    reasons, `venue` on 221, `goals_witness` on 124, `first_read` on 95. The field was taken out of the stop and its
    sentence stayed, so the file explains a field it does not hold, and a reader counting reasons counts a stop that
    is not there.

    The removals go in `stopped_removed` beside the fields taken out for not being losses, so one map answers for
    both and nothing disappears without a line. A stop whose reasons all go keeps its fields and its own reason
    sentence: the fields are the stop, the sentences are the explanation of them.
    """
    st = (doc or {}).get('stopped')
    if not isinstance(st, dict):
        return []
    reasons = st.get('reasons')
    if not isinstance(reasons, dict) or not reasons:
        return []
    named = set(st.get('fields') or [])
    gone = sorted(k for k in reasons if k not in named)
    if not gone:
        return []
    st['reasons'] = {k: v for k, v in reasons.items() if k in named}
    if not st['reasons']:
        st.pop('reasons', None)
    # The reason itself is written, not a marker about it: the field left the stop, and the sentence that explains
    # why it had no value is the evidence. `reason_for_a_field_the_stop_does_not_name` said where the sentence came
    # from instead of what it said (313 values on the served set at 2026-12-11T10:28:23Z). The sentence has no token
    # of its own, so it gets the same one the absent maps get.
    doc['stopped_removed'] = dict(doc.get('stopped_removed') or {},
                                  **{f: ('%s: %s' % (NO_TOKEN_PREFIX, str(reasons.get(f) or '').strip())
                                         if str(reasons.get(f) or '').strip() and not reason_has_a_token(reasons.get(f))
                                         else reasons.get(f))
                                     for f in gone})
    return gone


def stop_names_a_field_the_document_publishes(doc):
    """Take out of a document's stop every name the document itself publishes a value for, and say which went.

    The stop is built from a comparison against the previous document, and a stopped row keeps the block the build
    that stopped it wrote. When the field comes back - a block that was empty is read again, a meeting list arrives -
    the document carries the value and the stop still says it has none. Measured on the served set at
    2026-12-10T09:54:14Z: 64 of the 129 stopped documents name at least one path they publish a value for, 275 names
    in all - `h2h.no_meetings_ar` on 27 documents, whose block carries "مفيش مواجهات سابقة", and
    `teams.<side>.next_match.date` on 9, whose block carries a date, a competition and a match url.

    A stop that names a field the same file prints is a sentence the file contradicts, and a reader who checks one
    stops trusting the block. The names go and the removal is written in `stopped_removed`, so the block shrinks
    visibly. A stop left with no name is not a stop, and the block goes with its last field.
    """
    st = (doc or {}).get('stopped')
    if not isinstance(st, dict):
        return []
    fields = st.get('fields') or []
    if not fields:
        return []
    values = field_values(doc)
    gone = [f for f in fields if str(values.get(f) or '').strip()]
    if not gone:
        return []
    keep = [f for f in fields if f not in gone]
    if keep:
        st['fields'] = keep
        if isinstance(st.get('reasons'), dict):
            st['reasons'] = {k: v for k, v in st['reasons'].items() if k in keep}
    else:
        doc.pop('stopped', None)
    # Nothing goes into `stopped_removed`. This path publishes a value, so no value was removed, and a removal
    # record for a field the same file prints is a record of a removal that did not happen. It carried
    # `the_document_publishes_a_value_at_this_path` - an internal marker that escaped into published data and read
    # as a reason to anything counting reasons (18,471 values on the served set at 2026-12-11T10:28:23Z).
    return gone


def is_a_build_stamp(field):
    """True when the path names something a build wrote about itself, not something a page states.

    Pipeline parent 2026-12-10: the three index keys `shadowed_by`, `shadowed_reason` and
    `no_read_reason_code` are names the row writes about its own work, and they were being counted as stopped
    fields. A stop that names a mark says nothing about the fixture, exactly like the flags already listed.
    """
    return field.split('.')[0] in BUILD_METADATA


def stopped_row(prev_row, stopped, absent, centre_facts=None, reads=None):
    """The row that stands when a build cannot restate a published field: the last published row, plus why.

    The row says WHY each field went, from this build's own absence record, so a
    gate can tell a correction (absent: not_played) from a loss (a page was read and had nothing). Without the
    reasons every drop looks the same and the gate learns to ignore all of them.
    A stop holds back the field it cannot prove, not the facts the centre states every
    cycle. Status, score and kickoff come from the centre and publish even when the row is stopped.
    """
    # Filtered here as well as in note_dropped, because a stop reaches this
    # function from more than one producer and the guard found 466 rows still naming `written_at` after the first
    # filter. A build stamp is never a field a page states, whichever pass put it in the list.
    fields = [f for f in ((stopped or {}).get('fields') or [])
              if f not in BUILD_METADATA and f not in NOT_A_LOSS_PATHS and is_loss(f)
              # a field the build withdrew on purpose carries its state in `absent`; a stop on it would serve the
              # withdrawn value from the last published copy, which is the opposite of what the withdrawal did
              and str((absent or {}).get(f) or '') != 'not_published'
              and str((absent or {}).get(f.split('.')[0]) or '') != 'not_published'
              # a block that is gone with its reason written down is not a lost value
              and not (f.split('.')[0] == 'h2h' and (absent or {}).get('h2h'))]
    row = dict(prev_row or {})
    # A stop that names no field is not a stop. On the served file the stamp
    # filter took the stamp out of `fields` and left the block standing with an empty list on 414 of 468 rows,
    # and the index grew 557,298 -> 947,492 bytes with the same 476 rows. The block goes with its last field.
    if fields:
        row['stopped'] = dict(stopped or {}, fields=fields,
                              reasons={f: stop_reason(f, absent, reads) for f in fields})
    else:
        row.pop('stopped', None)
    # The row carried the PREVIOUS document's absent map and only the centre
    # facts were refreshed, so a reason written for an id that has since been corrected outlived the correction
    # and sat beside the value it denied. This build's own absence record is merged in, and any reason for a
    # field that carries a value is dropped with the removal recorded on the row.
    row['absent'] = dict(prev_row.get('absent') or {}, **(absent or {}))
    row.update(centre_facts or {})
    stale_absent_dropped(row, row.get('absent'))
    return row


def carry_h2h_labels(doc, prev_doc, dropped=()):
    """A head-to-head meeting keeps the Arabic competition label the last build published for it.

    28 rows were frozen because a meeting's league had no Arabic name in
    build_match_h2h_ar.MAP on this cycle, so `h2h.matches.#.competition_ar` went missing and the stop rule held
    the whole page. The label is not a number that can drift: the same meeting, the same league, the same word.
    It is carried as it was, and the row says it was carried.
    """
    new_rows = (doc.get('h2h') or {}).get('matches') or []
    old_rows = ((prev_doc or {}).get('h2h') or {}).get('matches') or []
    # A name this build removed by evidence is not carried back. Carrying is for a
    # label this cycle could not restate; it is not a way for a rejected name to come back in through the
    # previous file, which is the same value outliving the fact it described.
    no_carry = set(dropped or ())
    if not new_rows or not old_rows:
        return 0
    known = {}
    for r in old_rows:
        if r.get('competition_ar'):
            known[(r.get('utc'), r.get('home_ar'), r.get('away_ar'))] = r['competition_ar']
    # The label being carried is checked against the two clubs before it is
    # carried. A label the clubs contradict is not carried: the row says the label was carried and could not
    # be verified (`carried_unverified`), keeps the label it refused for the record, and prints no competition
    # rather than the wrong one. This is the second layer - the source map stopped naming these rows at all.
    fx_home, fx_away = _fixture_team_ids(doc)
    carried = rejected = 0
    for r in new_rows:
        if not r.get('competition_ar'):
            key = (r.get('utc'), r.get('home_ar'), r.get('away_ar'))
            if key in no_carry:
                continue
            label = known.get(key)
            if not label:
                continue
            verdict, why = h2h_label_verdict(competition_label(label), fx_home, fx_away)
            if verdict == 'contradicted':
                r['carried_unverified'] = True
                r['competition_ar_rejected'] = {'value': competition_label(label), 'why': why,
                                                'carried_from': 'the previous published file'}
                r['competition_ar_absent'] = 'label_rejected'
                rejected += 1
                continue
            r['competition_ar'] = competition_label(label)
            r['competition_ar_carried'] = True
            carried += 1
    if rejected:
        doc['h2h_carried_unverified'] = rejected
    return carried


def _fixture_team_ids(doc):
    """The two club ids this document is about, from its own match_key."""
    key = str((doc or {}).get('match_key') or '')
    ids = re.findall(r'ys:(\d+)', key)
    if len(ids) >= 2:
        return ids[0], ids[1]
    return None, None


SCORE_VERDICTS = {'filled': 0, 'dropped': 0, 'untouched': 0}


NESTED_META = ('absent', 'dropped', 'stopped', 'key_mismatch', 'conflicts', 'renderings', 'has', 'coverage',
               'probed', 'stats_filed_under', 'carried_forward',
               # A removal record is not a value. `absent_dropped` says a field
               # was removed and why; `field_values` read it as a published value, so the next build saw it gone
               # and wrote a reason for the loss at a path that was never a field - which is how the index came
               # to carry `absent["absent_dropped.referee.name_latin"]` while the document carried the same fact
               # as `absent_dropped: {referee.name_latin: reason}`. One fact, two shapes, because one function
               # was reading a record as a value.
               'absent_dropped', 'stats_withheld', 'unwitnessed_return_refused',
               # 2026-12-11 (parent): `inherited_from` says where a carried block came from when its old read time
               # was a file's build date and had to come off. It is a record about the block, not a value a page
               # states: read as a value, the next build that restates the block from a real read would find it
               # gone and stop the row for a field that was never content.
               'inherited_from',
               # A removal record is not a value, and these two were read as one. `stopped_removed` says which
               # fields a stop took off the row; `rejected_stop_names` says which names the row refused to stop
               # for. Read back as published content, the next build found `stopped_removed.data_as_of` gone from
               # a document that had no reason to carry the previous build's record, called it a lost value, and
               # stopped the row again - writing the record of removing the record, one level deeper each cycle.
               # Measured on the 2026-12-10 22:36Z index: 470 of 672 stopped rows were stopped on
               # `stopped_removed.*` paths alone with not one real field among them, and 639 carried a
               # `stopped_removed.stopped_removed.*` path. A row that stops itself never publishes again.
               'stopped_removed', 'rejected_stop_names')
# 2026-12-11 (parent): read by the nested path walk in the function below it (the `any(part in NESTED_NOT_A_VALUE ...)`
# test), which decides whether a dotted path into a row names a value at all or only the provenance beside one. It is
# not a stamp vocabulary: `read_at_utc` is in it because a read time inside a provenance node is bookkeeping for that
# node, not a field a card shows. Exempted by name in tests/test_one_stamp_one_definition.py.
NESTED_NOT_A_VALUE = ('provenance', 'sources', 'source', 'source_url', 'read_at_utc', 'source_key',
                      'name_ar_source', 'name_ar_alternate', 'name_ar_absent', 'name_ar_generated', 'note',
                      'reason', 'reasons', 'allowed', 'fields',
                      # A mark this build writes about a value's standing is not a
                      # value a page stated. `competition_ar_unverified`, the rejected label beside it and the
                      # `carried_unverified` flag are records of a decision; read as values they would come back
                      # as paths the next build "lost" and stop the row for telling the truth.
                      'competition_ar_unverified', 'competition_ar_rejected', 'competition_ar_absent',
                      'carried_unverified', 'unreadable_reason', 'unreadable_rows',
                      # The Latin spelling of a name the source does not give in
                      # Arabic, and the count of rows a block prints, are marks about the row too. When the
                      # next read supplies the Arabic name, `home_name` goes - and that is a correction, not a
                      # value the row lost.
                      'home_name', 'away_name', 'name_source', 'name_script', 'shown',
                      'finished_matches_source')


def published_doc(mk):
    """The entry this build replaces, as it stands on disk, so a value that went can be named at its own path."""
    path = os.path.join(ROOT, OUT_DIR, slug(mk) + '.json')
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def carry_state_blocks(doc, prior):
    """The blocks this builder does not own come back from the published copy, unchanged.

    Owner 2026-12-17 (parent 09:44 Cairo): `refresh-match-details` #642 built three documents that no longer
    carried a block the published copy still had - `goals_stale_dropped` on one, `stopped` on two - and
    `guard_content_not_lost.py` refused the push, correctly, because a key left the file with nothing saying it
    went. The fix is not a `removed:` line: a declaration that covers a removal is what the guard exists to
    refuse. It is that a lane rebuilding a file it does not wholly own returns the fields it does not write as it
    found them.

    `stopped` and `goals_stale_dropped` are the two blocks in this tree that another writer puts on a row and
    this build re-decides: `stopped` says the row is held on the last published version because a field the
    previous build published has no value in this one, and `goals_stale_dropped` records the two numbers a goal
    list was dropped for. Neither is a value this build computes about the fixture; both are the row's own
    account of why something is missing, and a build that has nothing to say about them must not delete them.

    Returns the keys carried, so a caller can count them. A block this build did write, even differently, is
    left exactly as this build wrote it: only an absent block comes back.
    """
    carried = []
    if not isinstance(prior, dict) or not isinstance(doc, dict):
        return carried
    for key in ('stopped', 'goals_stale_dropped'):
        if key in doc:
            continue
        if key not in prior:
            continue
        doc[key] = prior[key]
        carried.append(key)
    return carried


def field_values(doc):
    """Every value an entry publishes, by dotted field name, at any depth.

    A value inside a composite field is a field too. A path through a list element has
    no field name of its own - a list with fewer rows is the same field with fewer rows, not a field that went -
    and a provenance entry says where a value came from, so it is not a value of its own.
    """
    out = {}
    stack = [((), doc)]
    while stack:
        path, node = stack.pop()
        if isinstance(node, dict):
            for k, v in node.items():
                stack.append((path + (str(k),), v))
        elif isinstance(node, list):
            for v in node:
                stack.append((path + ('#',), v))
        elif node is not None:
            if any(part in NESTED_NOT_A_VALUE for part in path):
                continue
            # A sentence written beside a value to say another source disagrees is not a value of its own. Read as
            # one, it would be a published field that goes the cycle the disagreement clears, and the row would
            # stop for a record of a conflict rather than for anything a page states.
            if str(path[-1]).endswith('_conflict') or str(path[-1]) == 'conflict_note':
                continue
            if not path or path[0] in NESTED_META:
                continue
            out['.'.join(path)] = node
    return out


# A field whose ABSENCE is itself the state is not a loss of one, and it
# must not stop the row. `goals_witness` is popped the moment a goals block becomes witnessed, so a better block
# read as a lost field; `first_read.why` goes when the first read is no longer the question. The owner's rule is
# that absent data is omitted, not that the row freezes - and the freeze is the worse defect because it is
# invisible. Measured on the 2026-12-09 05:33Z index: 499 of 930 rows were stopped, 191 of them ONLY on
# goals_witness.*, and all 191 carried a published goals block (190 of those on a finished match) - a witnessed
# block was replaced by an unwitnessed one. Still a loss, so the row still stops: `score`, `status`, `status_365.*`,
# `goals`. Those going missing says something is broken rather than that a block was never there.
# `venue` and `referee.name_latin` stay a loss for now - 261 of the
# 308 rows that also name other fields have not started, where a missing venue line is a nuisance and not damage.
# One change, one measurement; the venue item opens after this one has landed.
# `status_365` is the same defect as `goals_witness`. It is written only when the
# 365 game object was read (`if g.get('statusText')`), so a cycle that read this fixture from another source drops
# it - measured on the 05:33Z index: 11 rows stopped on `status_365.*` alone, every one `not_started`, with the
# written reason naming a filgoal read. The absence is a source swap, not worse data, and `status` (the field the
# screen draws, taken from the centre every cycle) is untouched. A stale value moved across cycles is worse than
# none, so nothing is carried: the field is dropped and the row publishes.
NOT_A_LOSS_TOP = ('goals_witness', 'first_read', 'status_365')

# A part of the ground the screen does not draw protects nobody by holding a whole row back, and a row frozen
# on the last published copy ages into stale data: the rule that guards against loss ends up causing a bigger one.
# These are parts of the ground the screen does not draw: capacity, the country code, the Latin name and the source
# kind. Losing one of them is still recorded - the path stays in `dropped.fields` with a written reason in `absent`,
# and the gate counts it as `venue_subfield_missing` - but it no longer holds the whole row back. The fields the
# screen does draw (the venue itself, the referee, the round) stop the row exactly as before.
NOT_A_LOSS_PATHS = ('venue.capacity', 'venue.country_code', 'venue.name_latin', 'venue.source_kind',
                    'venue.city_ar',
                    # 2026-12-11 (parent): `read_age_hours` and `stale_reading` are written by this build from the
                    # row's own stamps (`settle_referee_reading`), not stated by any page, and the stop comparison
                    # runs before that function does. A row whose referee gains a name this cycle therefore looked
                    # like a row that lost them: measured on the local build, 38 rows stopped on these two paths
                    # alone the moment the ys page started filling an Arabic referee. Same defect as `data_as_of`:
                    # a mark this build writes is never a value a page stopped stating.
                    'referee.read_age_hours', 'referee.stale_reading',
                    # the Arabic venue name is published only when a source states it. A rule-built spelling is
                    # withdrawn, the Latin name is what the screen draws, and the withdrawal is recorded in
                    # `absent` at its own path. Freezing the row instead would keep the bad name on the screen,
                    # which is the defect the withdrawal exists to end.
                    'venue.name_ar',
                    # 2026-12-11 (parent): the Latin spelling of a referee is the subfield, not the referee. The
                    # screen draws the Arabic name when a source states one, and a document that has no referee at
                    # all records `absent.referee` with its reason (every one of the published documents without a
                    # referee carries that record). What the stop was protecting was a name only the excluded
                    # source had: measured on the served set at 2026-12-10T22:59:56Z, 11 rows froze on
                    # `referee.name_latin` alone, every one of them on a Latin name read on 2026-12-08 from a page
                    # this lane no longer reads, while the sources read this cycle stated no referee - so the row
                    # held every other field, including the ones that did move, on a spelling it could not restate.
                    # The absence stays recorded in `dropped` and `absent`; it no longer holds the whole row.
                    'referee.name_latin')

# A reason is prose about an absence, not a value a page states. `absent_reason.goals` is derived from the score
# in the same write, so it appears on the cycle a gap opens and goes on the cycle the gap closes: a path written
# one cycle and not the next is the absence moving, not a value lost. Reading it as a loss stopped 44 rows on the
# 16:45 build, every one of them for a sentence the build had just rewritten, and a row frozen on its last
# published version is the stale data the stop rule exists to prevent.
REASON_PATHS = ('absent_reason', 'dropped_reason')


def is_a_reason_not_a_value(path):
    """Whether a path names the record of an absence rather than a value a page states.

    A block says why one of its keys is not published by writing `<key>_absent` beside where the key would be, and
    the row carries the sentence under `no_read_reason`. Those are the pipeline's own words about a value, not the
    value: the build writes one where a field used to be, and the next build finds the path gone and counts it as a
    field the last build published. Measured on the served set at 2026-12-10T09:25:51Z: 175 of the 276 stopped
    documents name a reason as a lost field, 229 of the names are `next_match_absent`, and on 149 of those documents
    the reason is the only thing the stop names - the row is frozen on an old copy because its own record of a drop
    went missing.

    Only the last segment is read: `teams.home.next_match_absent` is a reason, `teams.home.next_match` is not.
    """
    last = str(path or '').split('.')[-1]
    return last.endswith('_absent') or last == 'no_read_reason'


# A block whose only source is a source this lane is not allowed to read is not published, and its going is not a
# loss to freeze a row over: there is nothing to restate, and no permitted page was ever going to state it.
# Owner 2026-12-11 (parent): the last five results are read only from `team_blocks/<team id>.json`, a FotMob team
# page, and FotMob is excluded by the owner's rule - so the block published content from a source whose terms
# forbid it. It leaves the published file, every document says why at `absent.form`, and it is not read back as a
# lost field.
# `form` was retired here on 2026-12-11 because its only source was a FotMob team page and FotMob is excluded. It
# is not retired any more: the last results are computed from the centre's own finished matches (see
# `form_from_centre`), so the block has a source this lane may read and no longer has to be withheld. A block whose
# only source is excluded stays in this map; a block that stopped needing that source leaves it.
RETIRED_BLOCKS = {}


RETIRED_BLOCK_SIDE_PATHS = frozenset(n + '_identity' for n in RETIRED_BLOCKS)


def retire_a_block_with_no_permitted_source(doc):
    """Take a retired block out of a document, say why at its own path, and stop the index claiming it has one.

    Runs on the documents this build rebuilds and on the documents it carries: a carried file is the copy that
    still serves the block, so a retirement that only touched rebuilt rows would leave most of the tree publishing
    a block whose source is excluded.
    """
    changed = False
    for name, why in RETIRED_BLOCKS.items():
        if name in doc:
            doc.pop(name)
            changed = True
        if name + '_identity' in doc:
            doc.pop(name + '_identity')
            changed = True
        absent = doc.setdefault('absent', {})
        if absent.get(name) != why:
            absent[name] = why
            changed = True
        if isinstance(doc.get('has'), dict) and doc['has'].get(name):
            doc['has'][name] = False
            changed = True
    return changed


# A reference to a page this lane may not read is recorded on the row: not erased, and not left standing.
# Owner 2026-12-11 (parent): "النضف بيقول إن القيمة كانت من مصدر مش مسموح - مش بيشيلها في صمت." The shape is the
# centre's (`publish_guard.scrub_provenance_banned_sources`): the reference becomes `not_permitted_source` and the
# value it held stays beside it in `value_source_banned_was` with `value_source_banned_host`, so a reader who asks
# "فين المرجع؟" finds the answer on the row. Erasing it instead would leave the file claiming the value has no
# source at all, which is the worse lie.
#
# An image the app draws is a different defect with its own name in the gate: blanking every photograph and crest
# would be the worse one, so an asset is left alone and reported.
ASSET_FIELDS = frozenset(('photo', 'crest', 'logo', 'image', 'photo_url'))
# The record itself holds the forbidden url, and reading it as a claim would make the record the defect.
# Owner 2026-12-13 (parent): the record of a refused reference is redacted now, so the guard needs no exception
# for it. An empty set is the point: the rule is "no forbidden host anywhere", and the check below walks every
# field. Adding a name back here is the mistake this commit removes.
BANNED_RECORD_FIELDS = frozenset()


def _host_of_a_url(url):
    try:
        return (url.split('://', 1)[1].split('/', 1)[0] or '').lower()
    except IndexError:
        return ''


# The owner's rule (2026-12-12): the ban is on the source, not on the fact. A value a permitted source can supply is
# re-sourced and stays; a value whose only source is on the banned list comes off the card. These are the fields the
# owner named as carrying no permitted source at all: a club colour and a coach's photo. They are dropped, and the row
# keeps the value and the host in a `_dropped` record, the same shape a referee name that came off the card leaves.
BANNED_SOURCE_DROPPED_FIELDS = frozenset(('colour', 'photo'))


def _without_the_host(url):
    """The path of a url with the scheme and the host cut off, so a drop can be described without being reachable.

    `/image_resources/playerimages/1840494.png` says which image was removed and cannot be loaded by a reader or a
    screen. A value that is not a url comes back as an empty string: nothing else reaches this function, because the
    caller only calls it for a field whose provenance named a forbidden host.
    """
    text = str(url or '')
    if '://' not in text:
        return ''
    rest = text.split('://', 1)[1]
    return ('/' + rest.split('/', 1)[1]) if '/' in rest else ''


def drop_a_value_whose_only_source_is_banned(doc):
    """Take off the card every value in BANNED_SOURCE_DROPPED_FIELDS whose own provenance names a banned host.

    The test is the field's own provenance record, not the document and not the block: a coach photo a permitted
    source supplied carries no `value_source_banned_host` on `provenance.photo` and is left exactly as it is. Measured
    on the published tree at f90bcb960: 1,751 coach photos were filled and 1,688 of them named a banned host, so this
    must drop 1,688 and leave 63.

    Runs last, after every pass that can write one of these fields, and before the document is written.
    """
    dropped = []

    def walk(node, path):
        if isinstance(node, dict):
            prov = node.get('provenance')
            if isinstance(prov, dict):
                for field in BANNED_SOURCE_DROPPED_FIELDS:
                    rec = prov.get(field)
                    if not isinstance(rec, dict) or not _a_host_the_policy_forbids(
                            rec.get('value_source_banned_host')):
                        continue
                    value = node.get(field)
                    if value in (None, '', [], {}):
                        continue
                    # Owner 2026-12-13 (parent), decision (a): the record of a drop may not carry the forbidden
                    # url itself. The guard that refuses a banned host anywhere in the document is right, and it was
                    # tripping on the very record that exists to prove the value was removed - the record kept the
                    # url in `value`, so the evidence of the removal was the last reference to the page. The record
                    # now keeps the shape of what was dropped and not the way to reach it: `ref` is the path with
                    # the host cut off, which is enough to say what was there and not enough to load it.
                    kept = {'dropped': True,
                            'reason': 'banned_domain',
                            'ref': _without_the_host(value),
                            'at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}
                    if rec.get('source'):
                        kept['named_by'] = rec['source']
                    kept['provenance'] = dict(rec)
                    node[field] = None
                    node[field + '_dropped'] = kept
                    dropped.append('%s.%s' % (path.strip('.'), field))
            for k, v in node.items():
                if k == 'provenance':
                    continue
                walk(v, path + '.' + k)
        elif isinstance(node, list):
            for v in node:
                walk(v, path + '[]')

    walk(doc, '')
    return dropped


def a_forbidden_source_is_recorded_not_erased(doc):
    """Record every reference to a page the policy forbids, and keep on the row what it held.

    Returns [(path, host)] so the build can print how many moved: a record nobody can see is a record that gets
    argued about a week later. The banned test is `publish_guard.is_banned_source`, the same predicate the write
    path and the gate use, so the three cannot drift into disagreeing about what a banned host is.
    """
    moved = []

    def walk(node, path):
        if isinstance(node, dict):
            for k, v in list(node.items()):
                sub = '%s.%s' % (path, k) if path else str(k)
                if (isinstance(v, str) and k not in ASSET_FIELDS and k not in BANNED_RECORD_FIELDS
                        and publish_guard.is_banned_source(v)):
                    publish_guard.record_banned_source(node, v)
                    node[k] = publish_guard.NOT_PERMITTED_SOURCE
                    moved.append((sub, node['value_source_banned_host']))
                else:
                    walk(v, sub)
        elif isinstance(node, list):
            for i, v in enumerate(node):
                walk(v, '%s[%d]' % (path, i))

    walk(doc, '')
    return moved


_BANNED_STRIPPED = {'documents': 0, 'blocks': 0, 'references': 0, 'examined': 0}


def strip_banned_source_blocks(doc):
    """A block whose only evidence is a page the policy forbids is not evidence: drop the block, record why.

    2026-12-13 (parent 01:10): the lane refused to publish 21 documents because one of them carried two fotmob
    references inside its coaches block. One row's defect stopped the feed for ten hours. The block goes whole -
    a coach block with its source cut out is a claim standing on nothing - and `absent.<block>` says what was
    removed and which host forced it, so the document publishes and the gap is named rather than silent.
    """
    _BANNED_STRIPPED['examined'] += 1
    keep = {'schema', 'match_key', 'absent', 'note'}
    removed = {}
    for key in list(doc.keys()):
        if key in keep:
            continue
        hits = publish_guard.find_banned_sources(doc[key])
        if not hits:
            continue
        hosts = sorted({h['host'] for h in hits})
        doc.pop(key, None)
        absent = doc.get('absent')
        if not isinstance(absent, dict):
            absent = {}
            doc['absent'] = absent
        absent[key] = 'banned_source_removed: %s' % ', '.join(hosts)
        removed[key] = hosts
        _BANNED_STRIPPED['blocks'] += 1
        _BANNED_STRIPPED['references'] += len(hits)
    if removed:
        _BANNED_STRIPPED['documents'] += 1
    return removed


def no_forbidden_source_survives_the_record(doc, path=None):
    """Refuse to write a document that still names a forbidden page in a shape the record did not reach.

    The record only reaches the values it walks, and a shape it missed would ship quietly. The assert is what turns
    that into a failed run instead of a leak - the same split the centre's write path uses.
    """
    left = [(h['path'], h['host']) for h in publish_guard.find_banned_sources(doc)
            if str(h['path']).split('.')[-1] not in ASSET_FIELDS
            and str(h['path']).split('.')[-1] not in BANNED_RECORD_FIELDS]
    if left:
        raise publish_guard.BannedSource(
            '%s: %d reference(s) to a page the policy forbids survived the record, first at %s (%s)'
            % (path or 'document', len(left), left[0][0], left[0][1]))


ROUND_WITHDRAWN = ('the centre withdrew this round and recorded the reason; the feed follows the centre rather '
                   'than freezing the row on the copy that still carries it')


def follow_the_centres_round_withdrawal(doc, rec):
    """A round the centre withdrew is not a round this file keeps serving.

    The centre records why it withdrew a round: `round_ar_absent` (a state such as `not_read` or
    `page_has_no_round`) or `round_dropped` with `reason: removed_unwitnessed` and `provenance.witness: none`. This
    lane read `round_ar` alone, so the withdrawal reached it as a value that went missing and the row froze on the
    copy that still carries the round. Measured on the served set at 2026-12-10T22:59:56Z: 18 rows were held on
    `round` alone, every one a fixture the centre had already withdrawn the round from (54 rows carry
    `round_dropped`, 412 carry `round_ar_absent`).
    """
    rec = rec or {}
    if not (rec.get('round_ar_absent') or rec.get('round_dropped')):
        return False
    state = str(rec.get('round_ar_absent') or (rec.get('round_dropped') or {}).get('reason') or 'not_read')
    why = state + ': ' + ROUND_WITHDRAWN
    changed = False
    if doc.get('round'):
        # a round a page states is that page's value, and the centre withdrawing its own copy does not overrule it:
        # only the copy this file took from the centre is withdrawn with it
        if str((doc.get('round') or {}).get('source') or '') != S_CENTRE:
            return False
        doc.pop('round')
        changed = True
    absent = doc.setdefault('absent', {})
    if absent.get('round') != why:
        absent['round'] = why
        changed = True
    return changed


def is_loss(path):
    """Whether a published path that went missing is a loss the row has to stop for."""
    p = str(path or '')
    if p.split('.')[0] in REASON_PATHS:
        return False
    # a retired block, and the note beside it saying which identity it was read under, are both gone on purpose
    if p.split('.')[0] in RETIRED_BLOCKS or p.split('.')[0] in RETIRED_BLOCK_SIDE_PATHS:
        return False
    # A reason is not a value. The stop rule counts a path the previous file carried and this build cannot restate,
    # and a reason for a drop is written by the build itself - so a build that writes it and a later build that does
    # not reads as a published value that went missing, which freezes the row on the copy the reason was about.
    if is_a_reason_not_a_value(p):
        return False
    # A path inside a build record is not a value, and the record is named by its segment, not by the whole path.
    # `NESTED_META` names `inherited_from`, but the record writes `referee.inherited_from.file`, and the stop
    # comparison measures the whole path - so the rule and the thing it measured had different shapes and three rows
    # stopped for a field that was never content. Matched by segment for the same reason the record is written that
    # way: anything under a metadata name is metadata, however deep it sits.
    if any(seg in NESTED_META or seg in BUILD_METADATA for seg in p.split('.')[1:]):
        return False
    # A path inside a path the lane already declared not-a-loss is not a loss either: `venue.name_latin` is declared
    # and `venue.name_latin.source` must follow it, not the other way round.
    # Strictly under the declared path, never equal to it: `venue.name_ar` is a value a screen prints and a loss when
    # it goes; `venue.name_ar.source` is the note beside it.
    if any(p.startswith(str(q) + '.') for q in NOT_A_LOSS_PATHS):
        return False
    # A build mark is never a loss, wherever the question is asked. The two
    # callers already filter BUILD_METADATA themselves, and this keeps a third one from reintroducing the defect
    # the list exists to prevent: a flag this build writes about its own work read as a value a page stated.
    return bool(p) and p.split('.')[0] not in NOT_A_LOSS_TOP and p.split('.')[0] not in BUILD_METADATA


# The states this build writes when a value is not published, and each one means the value was not there to
# publish rather than that a page stopped stating it. Only these excuse a lost path; a sentence is not a state.
# `probed_empty` is deliberately NOT here: it says the page that states this field was read this cycle and did not
# carry it, which is the one case where a published value really did go out of the source, and that is what the
# stop rule exists for.
LOSS_EXCUSING_STATES = frozenset((
    'no_source',            # no source can state this field for this fixture at all
    'not_read_this_cycle',  # the field's page was not read this cycle
    'not_probed',           # no page has been read for this fixture
    'no_team_page',         # the team block this field lives in was never read
    'team_page_without_form',
    'no_block_for_home_side', 'no_block_for_away_side', 'no_block_for_both_sides',
    'not_published',        # the pipeline withdrew the value on purpose
    'removed_unwitnessed',  # the centre withdrew it and recorded that nothing witnessed it
    'page_has_no_round', 'not_read',
    # the page that states this field is one this build is not allowed to read: the value is not missing from the
    # world, it is missing from the sources this lane may use. Both spellings are the same refusal: the build
    # writes `source_not_permitted` (build_match_details_feed.py:529 and :8088) and the publish guard's marker,
    # which the club-rating sentence was written with, is `not_permitted_source` (publish_guard.py:44). A reader
    # that knows only one of them excuses half the refusals this lane writes.
    'source_not_permitted', 'not_permitted_source',
    # form is computed from the centre now, so it can be absent for a reason the centre states about itself: a
    # team with no finished match behind this fixture, or a team the centre does not carry at all. Both are the
    # build's own vocabulary and both are read here, so a row that publishes fewer results this cycle is not
    # frozen on the copy that published more.
    'insufficient_history', 'team_not_in_centre',
))


def absent_says_why(doc, path):
    """Whether the document states why this path is not published this cycle, in a state that excuses the loss.

    The head-to-head block is published only when it carries a meeting (owner 2026-12-10), so a document that used
    to publish an empty block loses `h2h.*` on purpose and writes the reason at `absent.h2h`. Freezing that row
    would serve the empty block back out of the previous copy, which is the opposite of the rule.

    The same question is asked of every field now (owner 2026-12-11, parent): this function answered for `h2h` and
    nothing else, so a build that wrote `absent.form = no_team_page` on 21 rows watched the stop rule freeze every
    one of them anyway - the reason was written and never read. A reason is honoured at the field's own path or at
    the block that owns it, and only when it is one of `LOSS_EXCUSING_STATES`: the build's own vocabulary, not any
    text that happens to sit at that path.
    """
    p = str(path or '')
    top = p.split('.')[0]
    absent = (doc or {}).get('absent') or {}
    if top == 'h2h' and absent.get('h2h'):
        return True
    for key in (p, top):
        state = str(absent.get(key) or '').split(':')[0].strip()
        if state and state in LOSS_EXCUSING_STATES:
            return True
    return False


def states_not_published(doc, path):
    """Whether this document states, at this path or on the block that owns it, that the value is not published.

    A rule-built name is not published, and the build records that where the value used to be: `name_ar_absent`
    on the block, or `absent.<field>` for a block that is gone. The path and the state are written in the same
    cycle, so a path that went with that state written for it is a value this pipeline stopped publishing on
    purpose, not a value that went missing. Freezing the row on the last copy would keep serving the name the
    withdrawal exists to end, which is the defect it was withdrawn for.
    """
    p = str(path or '')
    head, _, tail = p.partition('.')
    absent = doc.get('absent') or {}
    if str(absent.get(p) or '') == 'not_published' or str(absent.get(head) or '') == 'not_published':
        return True
    blk = doc.get(head)
    if isinstance(blk, dict):
        return str(blk.get((tail or 'name_ar') + '_absent') or '') == 'not_published'
    return False


def _a_host_the_policy_forbids(host):
    """Whether this bare host is one the policy forbids right now.

    2026-12-13 (parent): the marker stores a host and `publish_guard.is_banned_source` answers about a URL, so a
    marker could never match the one predicate that owns the rule - the two were never going to agree. The host is
    given back the scheme it was stripped of, so the rule stays in one place instead of being copied into each
    reader where it can drift from it.
    """
    host = str(host or '').strip()
    return bool(host) and publish_guard.is_banned_source('https://%s/' % host)


def banned_source_paths(doc):
    """path -> host, for every node in `doc` whose provenance records a source this lane may not read.

    2026-12-13 (parent): the marker in the previous document was being read as the policy. `value_source_banned_host`
    was written when the owner had banned a host, and every later build read it back as "this source is still
    banned" - so the ban lived on in the data after `publish_guard.BANNED_HOSTS` was emptied by the owner's decision
    (856fc1eb1), and 151 of the 379 finished rows still carried `source_not_permitted:www.fotmob.com` over values
    the file was holding. The policy is `publish_guard.is_banned_source`, the one predicate the write path uses; a
    marker is a record of a past policy, never a rule of its own.
    """
    out = {}

    def walk(node, path):
        if isinstance(node, dict):
            host = node.get('value_source_banned_host')
            # the marker stores a bare host and `is_banned_source` answers about a URL, so the host is given the
            # scheme it was stripped of - the predicate stays the one the write path uses, and the rule is not
            # copied here where it could drift from it.
            if host and _a_host_the_policy_forbids(host):
                out['.'.join(path)] = host
            for k, v in node.items():
                if k in ('value_source_banned_host', 'value_source_banned_was'):
                    continue
                walk(v, path + [k])
        elif isinstance(node, list):
            for i, v in enumerate(node):
                walk(v, path + [str(i)])

    walk(doc or {}, [])
    return out


def banned_value_paths(doc):
    """[(block, field)] -> host, for the published values whose provenance names a banned source.

    Owner 2026-12-12 (parent): banning a source leaves a permanent hole in the data it already supplied. The values
    are still in the published files, marked `value_source_banned_host`, and no build can read them again - so the
    stop rule froze 773 of 806 rows for losing them, and each frozen row took 26 other fields with it. Measured on
    `2026-11-29|11:30|ys:8600|ys:8535`: the referee block's `name_latin` and `country` both carry
    `value_source_banned_host: www.fotmob.com`, and the row stopped for `referee.country_ar` among 27 paths.

    A value removed because its source is banned is not a value that went missing: it is a value the build is not
    allowed to restate, and the row can say so at the field. `('referee', 'country')` here means every gone path
    under `referee` that belongs to `country` is answered with that host, and `('coaches.home', '')` means the whole
    block is.
    """
    out = {}
    for prov, host in banned_source_paths(doc).items():
        segs = prov.split('.')
        if 'provenance' in segs:
            i = segs.index('provenance')
            out[('.'.join(segs[:i]), '.'.join(segs[i + 1:]))] = host
        else:
            out[(prov, '')] = host
    return out


def banned_reason_for(path, banned):
    """The host that banned this gone path, or None.

    The longest block wins, so `coaches.home.name_latin` is answered by the `coaches.home` marker rather than by a
    shorter one, and a path belongs to a field when its own segment starts with that field's name - the published
    block writes `country`, `country_ar`, `country_ar_source`, and all three come from the same provenance entry.
    """
    p = str(path or '')
    best = None
    for (block, field), host in banned.items():
        if p != block and not p.startswith(block + '.'):
            continue
        if field:
            rest = p[len(block) + 1:] if p != block else ''
            if not (rest == field or rest.startswith(field + '_') or rest.startswith(field + '.')):
                continue
        if best is None or len(block) + len(field) > best[0]:
            best = (len(block) + len(field), host)
    return best[1] if best else None


def note_nested(doc, prev_doc, allow=(), reads=None):
    """A value the previous published file carried and this build cannot restate, at any depth.

    The stop rule read only the top-level names, so venue.country_code could go from a
    published value to nothing between two reads of the same code and the row published anyway. Every value the
    previous file carried is checked at its own path: a path that is gone stops the row, and a path this build has
    no recorded reason for carries no reason, so it reads as a loss rather than a correction.
    """
    if not isinstance(prev_doc, dict):
        return []
    prev = field_values(prev_doc)
    now = field_values(doc)
    # A field already named at the top level is not named again by each of its values: the row is stopped once,
    # with the reason the top-level rule found.
    named = set((doc.get('stopped') or {}).get('fields') or []) | set((doc.get('dropped') or {}).get('fields') or [])
    # A path through a list element has no field name of its own - field_values spells
    # one with '#' - so a list with fewer rows is the same field with fewer rows, not a field that went. Those
    # paths were counted as lost values: four of the eight field_dropped errors left after patch 8 were
    # `stats_flagged_fields_dropped.#`, a list that simply came back shorter.
    gone = sorted(f for f in prev
                  if f not in now and '#' not in f
                  and f.split('.')[0] not in (allow or ()) and f.split('.')[0] not in named
                  and f.split('.')[0] not in BUILD_METADATA
                  # a reason that goes with the absence it described is not a path that went missing
                  and f.split('.')[0] not in REASON_PATHS)
    if not gone:
        return []
    # A nested value that disappears needs a state at its own path, exactly as a
    # top-level one does - venue.country_code going missing is the same event as venue going missing, just
    # smaller. The sentence names the sources this cycle read and what they did not state, so the row is not
    # silent at a path it used to publish. `absent` holds it because that is where the gate reads a field's state.
    _read_txt = ', '.join(reads) if reads else 'no source at all'
    # A value whose published provenance names a source this lane may not read is answered with that source and
    # never stops the row. Owner 2026-12-12 (parent): banning a source left a permanent hole in the values it had
    # already supplied, and the stop rule turned that hole into a frozen row that lost 26 other fields with it.
    _banned = banned_value_paths(prev_doc)
    if _banned:
        for _p in list(gone):
            _host = banned_reason_for(_p, _banned)
            if _host:
                doc.setdefault('absent', {})[_p] = 'source_not_permitted:%s' % _host
        for _blk in {b for b, _f in _banned}:
            if _blk in doc and block_has_value(_blk, doc.get(_blk)):
                continue          # the block still publishes something; the field-level reasons cover it
            _went = [f for f in prev if f == _blk or f.startswith(_blk + '.')]
            _host_any = next((h for (b, _f), h in _banned.items() if b == _blk), None) or \
                next((h for (b, _f), h in _banned.items() if b.startswith(_blk + '.')), None)
            if _went and _host_any and all(banned_reason_for(f, _banned) or f.startswith(_blk + '.sources')
                                          or f.startswith(_blk + '.provenance') for f in _went):
                _host = next((h for (b, _f), h in _banned.items() if b == _blk), None) or \
                    next((h for (b, _f), h in _banned.items() if b.startswith(_blk + '.')), None)
                doc.setdefault('absent', {})[_blk] = 'source_not_permitted:%s' % _host
    for _p in gone:
        # A specific reason already written for this path stands. What may not stand is
        # silence, or a bare `probed_empty` - a field the previous build published that is gone now needs a
        # written account, and a top-level field is no different from a nested one: four `stats` drops carried
        # `probed_empty` and were counted as unexplained for exactly that reason.
        _have = str((doc.get('absent') or {}).get(_p) or '').strip()
        if _have and _have not in UNKNOWN_STATES:
            continue
        _top = str(_p).split('.')[0]
        if doc.get(_top):
            doc.setdefault('absent', {})[_p] = (
                'the sources read this cycle (%s) state %s but not this value, so the block is published '
                'without it' % (_read_txt, _top))
        else:
            doc.setdefault('absent', {})[_p] = (
                'the sources read this cycle (%s) do not state %s at all' % (_read_txt, _top))
    dropped = doc.setdefault('dropped', {'fields': [], 'allowed': [], 'reason': NESTED_DROP_REASON})
    dropped['fields'] = sorted(set(dropped.get('fields') or []) | set(gone))
    # The removal is still recorded in `dropped` and still explained in `absent`; only the stop is withheld, so a
    # row whose only missing paths are marks publishes instead of standing on its last published version.
    stopped = doc.setdefault('stopped', {'fields': [], 'reason': NESTED_STOP_REASON})
    _stop = {f for f in gone if is_loss(f) and f not in NOT_A_LOSS_PATHS
             # the path is still recorded in `dropped` and explained in `absent`; what it
             # does not do is hold the row on the copy that carries the withdrawn value
             and not states_not_published(doc, f) and not absent_says_why(doc, f)}
    stopped['fields'] = sorted(set(stopped.get('fields') or []) | _stop)
    if not stopped['fields']:
        doc.pop('stopped', None)
    # Owner 2026-12-12: this returned every path it had looked at, and the caller unions that return value into the
    # stopped set - so a path excused here (a value whose source was banned, one the pipeline withdrew on purpose, one
    # with a written reason) was stopped anyway by the caller, and the excusal never reached the row. It returns what
    # it stopped; what it recorded is in `dropped['fields']` and in `absent`, which is where a reader looks for it.
    # The block reasons are written AFTER the stop set is built: a reason at the block answers the coverage
    # guard, but it must not excuse a loss whose source is allowed - that path still stops the row.
    # The coverage guard reads a row's reason at the BLOCK, not at each path inside it. Measured 2026-12-12: referee
    # went present 411 -> 197 and 203 rows refused the write while `absent['referee.country_ar']` named the reason on
    # every one of them - the reason was written where nothing reads it. A block that publishes nothing now says so
    # at the block too, so the row is accounted for wherever a reader looks. The count is printed with the paths it
    # walked, because a guard green on zero rows has proved nothing.
    _blocks_marked = 0
    for _blk in sorted({str(f).split('.')[0] for f in gone}):
        if not _blk or _blk in REASON_PATHS or _blk in BUILD_METADATA:
            continue
        # "publishes nothing" is measured on the paths this build actually carries, not on the block's shape:
        # block_has_value() answers a narrower question and reads a venue holding only its city as empty.
        if any(f == _blk or f.startswith(_blk + '.') for f in now):
            continue
        _abs = doc.setdefault('absent', {})
        if str(_abs.get(_blk) or '').strip():
            continue
        _host = next((h for (b, _f), h in (_banned or {}).items() if b == _blk), None) or \
            next((h for (b, _f), h in (_banned or {}).items() if b.startswith(_blk + '.')), None)
        if _host:
            _abs[_blk] = 'source_not_permitted:%s' % _host
        else:
            _abs[_blk] = ('the sources read this cycle (%s) state none of %s, so the block is published without it'
                          % (_read_txt, _blk))
        _blocks_marked += 1
    if _blocks_marked:
        print('absent reasons written at the block: %d block(s), %d path(s) walked' % (_blocks_marked, len(gone)))
    return sorted(_stop)


# The states that say nothing about why: the gate reads them as an unknown state on a field that went.
UNKNOWN_STATES = ('probed_empty', 'not_probed', 'no_source',
                  # a scored match with no goal list, or with fewer goals than the score, is a value that exists
                  # and this build could not get: the same kind of event as probed_empty, and a gap of ours
                  'scored_match_without_goal_list', 'goals_fewer_than_score', 'goals_more_than_score',
                  'goals_missing', 'source_does_not_cover')
# What a state means, in words, for a row that carries the token and lost the sentence beside it.
DROP_STATE_REASONS = {
    'source_wrong_match': ('read from a page filed under another fixture id, so the value was removed rather '
                           'than shown; a correction, not a loss'),
    'not_played': 'the fixture has not been played, so this value cannot exist yet',
    'removed_unwitnessed': ('the previous build published this and no page read this cycle states it, so it is '
                            'not restated'),
    # The sentence the dropped-field pass used to write into `absent` itself, which
    # the classifier cannot read as a state - so the row stated why and was still counted as if it had not.
    'not_read_this_cycle': ('the previous build published this field and this cycle read no source that states it'),
    'goals_published_in_centre': ('this build has no goal list for the fixture and match_center.json publishes '
                                  'its goals, so the block is absent here and the goals are not missing'),
}

NESTED_DROP_REASON = ('the previous build published these and no source read this cycle states them; nothing '
                      'here restates a value it cannot prove')
NESTED_STOP_REASON = ('a field the previous build published has no value in this build; the row is stopped and '
                      'the last published version stands')


def apply_a_proved_correction(row, corr):
    """Write a proved correction over this document's score, the same way the centre writes it.

    Owner 2026-12-17 (parent 22:11 Cairo): "build_match_details_feed.py مش بيستورد score_corrections.json خالص" - the
    index took the number the live read left and never saw the correction, so one fixture published 0-1 in
    match_center.json and 0-1 here while both pages say 2-0. The rule is the centre's: the corrected number, the page
    it was read from, the read time, and what it replaced kept on the row. A conflict note that said the two sources
    disagree is removed with it, because a proved value has one answer.
    """
    if not isinstance(row, dict) or not corr:
        return False
    score = row.get('score') if isinstance(row.get('score'), dict) else {}
    fixed = dict(score)
    fixed.update({
        'home': corr['home'], 'away': corr['away'],
        'source': corr.get('source') or score.get('source') or 'unstated',
        'as_of': corr['read_at_utc'],
        'verified_url': corr['source_url'],
        'verified_at': corr['read_at_utc'],
        'corrected_by': 'data/score_corrections.json',
        'superseded': corr['superseded'],
    })
    fixed.setdefault('side_basis', score.get('side_basis') or 'page_side_order')
    fixed.pop('conflict_note', None)
    fixed.pop('score_state', None)
    row['score'] = fixed
    row['score_verified'] = True
    row['score_source_state'] = 'sourced'
    if isinstance(row.get('score_at_validation'), dict):
        row.pop('score_at_validation', None)
    absent = row.get('absent')
    if isinstance(absent, dict):
        absent.pop('score', None)
        absent.pop('score_state', None)
    return True


def apply_the_proved_corrections(rows, corrections):
    """Apply every proved correction to a {match_key: row} map. Returns the keys it wrote."""
    done = []
    for key, row in (rows or {}).items():
        if apply_a_proved_correction(row, (corrections or {}).get(key)):
            done.append(key)
    return done


def row_file(row, fn_rel, exists):
    """The file a stopped row names, and never a reason beside a file that is there.

    The stopped row is the last published row, so it carries whatever that
    row said about its file - including a "no file for this key" reason written by an older build. Once this build
    can name a file that is on disk, that reason is no longer true and is dropped with it.
    """
    row['file'] = fn_rel if exists else None
    if row['file']:
        row.pop('file_absent_reason', None)
    else:
        row['file_absent_reason'] = ('no file for this key in %s/ and the stopped row has no published file '
                                     'standing for it' % OUT_DIR)
    return row


def mismatch_keys(doc):
    """The foreign keys on this row, always as a list: an empty list is a real "none", not a missing field."""
    out = []
    for m in ((doc or {}).get('key_mismatch') or []):
        if isinstance(m, dict) and m.get('key'):
            out.append(m['key'])
    return out


# A stamp this build puts on a document is not a field a page states, and the
# stop rule may never treat one as a published field that went missing. When the previous index came from another
# lineage, `written_at` differed on nearly every row and 466 of 471 rows were stopped for it - a stop signal with
# 466 false alarms buries the one that is real. The list is explicit so a new stamp has to be named here, and the
# guard below refuses a write that lets one through.
BUILD_METADATA = ('written_at', 'generated_utc', 'built_at', 'build_utc', 'built_at_utc',
                  # The age of the row's own content and the fields that cannot state theirs. Both are computed
                  # at write time from stamps already on the row, so they differ from the published document on
                  # every build and name no page: a stop that lists them says nothing about the fixture. Left out
                  # of this list they held 371 rows on the 15:37Z build - 654 stopped where there had been 283 -
                  # and every one of those stops named `data_as_of` first.
                  'data_as_of', 'data_as_of_absent',
                  # The reason an index-only row gives for having nothing read. It is written when nothing is read
                  # and gone once a page is, so a row that gets its first read lost a "published field" and was
                  # held on its index-only state, with the read it had just made thrown away.
                  'no_read_reason', 'no_read_reason_code',
                  # the score the goals list was checked against: derived from the row's own score, not stated by
                  # any page, so it is a mark this build writes and never a value a page stopped stating
                  'score_at_validation',
                  # Flags this build writes about its own work, not values a
                  # page states. `stats_corrected_on_stopped_row` was published inside `stopped.fields` as if it
                  # were a field name, and a stop that names a flag says nothing about the fixture.
                  'stats_corrected_on_stopped_row', 'stats_flagged_fields_dropped',
                  # `index_only` is the mark a build puts on a row it added to
                  # the index for a fixture nothing has been read for - it is not a value a page states. When
                  # the first page for such a fixture finally arrived, the rebuild dropped the mark, note_nested
                  # counted that as a lost field, and the stop rule restored the frozen row - probed false,
                  # index_only true - so the one cycle that could unfreeze the fixture was the cycle that
                  # re-froze it. Seven fixtures on the 12:27 build carried a verified page, a venue, a referee
                  # and coaches, and still published as unread. A mark that goes when the thing it marked is
                  # read is not a loss.
                  # `value_changed_at` is written by this build when a row's values become what they now
                  # are; no page states it. It sat in VALUE_STAMP_IGNORED only, which decides what counts as a
                  # value change, so the next build named it as a lost field and stopped every row it rewrote.
                  'value_changed_at',
                  # The two keys `a_field_states_the_language_it_is_in` writes about its own work. Without them
                  # here, a document whose conflicts are resolved this cycle loses `name_language_conflicts`, the
                  # stop rule reads that as a field the page stopped stating, and the row freezes on the cycle
                  # that should unfreeze it.
                  'name_language_fixes', 'name_language_conflicts',
                  # The key `decode_entities_once` writes about its own work. A document with no entity left to
                  # fix loses it on the next cycle, and the stop rule would read that as a field the page stopped
                  # stating - the row would freeze on the cycle that cleaned it.
                  'entities_decoded',
                  # Keys the index row writes about itself, not values a page states. They were counted as
                  # stopped fields (4 mentions of 554 on the 10:53 build, out of 106 distinct names), so the
                  # number of fields a build could not restate was four higher than the number of fields.
                  'shadowed_by', 'shadowed_reason', 'no_read_reason_code',
                  'index_only')


def note_dropped(doc, prev_row, allow=()):
    """Record the fields a previous build published that this one cannot prove, and never stop the cycle.

    This used to raise SystemExit, so one fixture without a value stopped the whole
    run - the index and every other match with it - while the workflow kept firing every half hour. A field this
    build cannot prove is a fact about this fixture: the row is written without it, the row says which fields
    went and why, and every other fixture publishes normally.
    """
    prev_has = (prev_row or {}).get('has') or {}
    dropped = sorted(f for f in (doc.get('absent') or {})
                     if prev_has.get(f) and f not in BUILD_METADATA)
    allowed = sorted(f for f in dropped if f in (allow or ()))
    # A field the previous build published and this one cannot prove is a loss, whatever state it carries. The
    # state says why the value is missing; it does not decide whether the row may publish without it. Excusing the
    # state here made the guard dead: `not_probed` on a venue the last build published passed the row through, so a
    # field could leave the screen with nothing stopped and nothing said. The excusal still applies where it is true
    # - to a field the previous row never carried, which is not in `dropped` at all - and to a correction the build
    # can prove, which is what `allow` is for.
    stopped = [f for f in dropped if f not in allowed and is_loss(f)]
    if dropped:
        # A reason already written for these fields stands. A venue removed because it
        # was read from another match's page is not "no source read this cycle states it", and replacing the
        # sentence with the generic one would lose the only account of why the value went.
        prior = doc.get('dropped') or {}
        prior_fields = set(prior.get('fields') or [])
        prior_detail = prior.get('wrong_page')
        keeps = bool(prior_detail) and set(dropped) <= set(prior_detail.get('fields') or [])
        doc['dropped'] = {'fields': dropped, 'allowed': allowed,
                          'reason': (prior.get('reason') if keeps else
                                     'the previous build published these and no source read this cycle states '
                                     'them; nothing here restates a value it cannot prove')}
        if prior_detail:
            doc['dropped']['wrong_page'] = prior_detail
        # A field that reaches this list with no state at all, or with a bare
        # `probed_empty`, is a drop the gate cannot read - indistinguishable from a bug. A top-level field has no
        # path for note_nested to write on, so it is answered here: what was read this cycle and what it did not
        # state, in a sentence, which is what makes a drop a correction instead of a loss.
        for _f in dropped:
            _have = str((doc.get('absent') or {}).get(_f) or '').strip()
            if _have and _have not in UNKNOWN_STATES:
                continue
            doc.setdefault('absent', {})[_f] = (
                'the sources read this cycle state no %s for this fixture, so the value the previous build '
                'published is not restated without a source that states it' % _f)
    if stopped:
        # A field that had a value and now has none is not published quietly. The
        # row is stopped: this build's version is not written and the last published row stands, with the
        # fields named. A correction the build can prove - statistics on a fixture that was never played - is
        # in `allow` and publishes, because there the value was wrong rather than lost.
        doc['stopped'] = {'fields': stopped,
                          'reason': 'a field the previous build published has no value in this build; the row is '
                                    'stopped and the last published version stands'}
    return stopped, allowed


def wrong_page_fields(out, cited):
    """Drop the fields read from the same wrong page as the stats block.

    A wrong stadium or a wrong referee is worse than none. When the stats block was
    read from another match's page, the venue and the referee in the same document came from that page too: the
    السد x القوة الجوية row carried Bosuilstadion in Deurne, Belgium and referee Bram Van Driessche, both read
    from the Belgian match the wrong id pointed at. The test is the document's own provenance: a field whose
    source_url carries the cited id was read from that page.
    """
    gone = []
    for f in ('venue', 'referee'):
        node = out.get(f) or {}
        urls = []

        def walk(n):
            if isinstance(n, dict):
                u = n.get('source_url') or n.get('url')
                if u:
                    urls.append(u)
                for v in n.values():
                    walk(v)
            elif isinstance(n, list):
                for v in n:
                    walk(v)

        walk(node)
        if cited and any(str(cited) in str(u) for u in urls):
            out.pop(f, None)
            out.setdefault('absent', {})[f] = (
                'read from the same page as the stats block, which is another match; the stadium and the '
                'official on that page are not this fixture\'s')
            gone.append(f)
    return gone


def flag_stats_on_published(mk, published, flags, stamp=None):
    """Return the published doc with only its stats correction applied.

    "A known-wrong stats block must never publish as verified, and it must not depend
    on another field being healthy." A row that is stopped for an unrelated field keeps every value it already
    published; the only thing that changes is the stats block that was read from another match's page.
    """
    fl = (flags or {}).get(mk)
    if not fl or not published or not (published.get('stats') or {}).get('rows'):
        return None
    out = dict(published)
    st = dict(out['stats'])
    st['flagged'] = {'reason': fl.get('why'), 'cited_id': fl.get('cited_id'),
                     'page_title': fl.get('page_title'), 'evidence': fl.get('source'),
                     'checked_at_utc': stamp,
                     'effect': 'rows that said verified now say id_mismatch'}
    rows = []
    for r in st.get('rows') or []:
        r = dict(r)
        if r.get('state') == 'verified':
            r['state'] = 'id_mismatch'
        rows.append(r)
    st['rows'] = rows
    out['stats'] = st
    out['stats_corrected_on_stopped_row'] = True
    out['stats_flagged_fields_dropped'] = wrong_page_fields(out, fl.get('cited_id'))
    return out


def keep_stop_on_corrected_doc(fixed, kept):
    """The corrected document is the last published file, so it is the stopped row's document - and it says so.

    On `2026-12-02|20:15|ys:10261|ys:10260` the index carried a stop block naming
    three fields and the document it points at carried `stopped: null` and a shorter `absent` map - the one row
    where the two copies of the row disagreed. The stop and the absence map are copied onto the corrected document
    so a reader of either file sees the same row.
    """
    for k in ('stopped', 'absent'):
        v = (kept or {}).get(k)
        if v:
            fixed[k] = v
    return fixed


def strip_generated_names(doc):
    """No Arabic name a rule built ships: not on the ground, not on a person.

    The rule that turned a Latin spelling into Arabic was closed on 2026-12-10 after it answered 3 of 165 grounds
    and wrote «ملعب إيل ماهالا» for El Mahalla Stadium. `build_venue` stopped writing one, and the close still did
    not reach the screen: a document this build does not rebuild keeps the block the last build published, and a
    stopped row is carried whole (`stopped_row`), so the rule's output was served again on 363 rows. This runs on
    the document that ships, after every carry, so a generated name cannot ride in on a previous file.

    A transliteration is the same defect one door over: a name built by a rule, drawn as if a page stated it. The
    table marks those rows `transliteration`, `apply` writes that onto the row, and this pass refuses them too.

    The Latin name stays and the block says why the Arabic is not there - the same contract as the referee and the
    coach. `name_ar_generated` is deleted outright: a wrong name parked beside a null `name_ar` is one fallback away
    from being drawn, and a name waiting to be shown wrong is the same defect as one shown wrong.

    Records of a comparison (`renderings`, `conflicts`) keep their entries: they carry `value`, not `name_ar`, and
    they are the written account of what was refused, not a name to draw.
    """
    counts = {'venue': 0, 'city': 0, 'parked': 0, 'marker': 0}

    def walk(node):
        if isinstance(node, dict):
            if (node.get('name_ar_source') in ('generated', 'transliteration')
                    and not node.get('name_ar') and 'value' not in node):
                # A source marker with no name under it is the record of a refusal that no longer has a value, and
                # it reads as a generated name still on the row. The reason belongs in `name_ar_absent`, which stays.
                # A comparison record (`value`, no `name_ar`) is left alone: it is the written account of what was
                # refused, and stripping its marker would leave a spelling with no note saying it was refused.
                node.pop('name_ar_source', None)
                if not node.get('name_ar_absent'):
                    node['name_ar_absent'] = 'not_published'
                counts['marker'] += 1
            if (isinstance(node.get('name_ar_alternate'), dict)
                    and node['name_ar_alternate'].get('name_ar_source') in ('generated', 'transliteration')):
                # an alternate spelling built by rule is the same invented value in a field one letter over.
                node.pop('name_ar_alternate', None)
                counts['marker'] += 1
            if node.get('name_ar_source') in ('generated', 'transliteration') and node.get('name_ar'):
                node.pop('name_ar', None)
                node.pop('name_ar_source', None)
                node['name_ar_absent'] = 'not_published'
                counts['venue' if any(k in node for k in ('name_latin', 'city', 'capacity')) else 'person'] += 1
            if node.get('city_ar_source') in ('generated', 'transliteration') and not node.get('city_ar'):
                node.pop('city_ar_source', None)
                if not node.get('city_ar_absent'):
                    node['city_ar_absent'] = 'not_published'
                counts['marker'] += 1
            if node.get('city_ar_source') in ('generated', 'transliteration') and node.get('city_ar'):
                node.pop('city_ar', None)
                node.pop('city_ar_source', None)
                node['city_ar_absent'] = 'not_published'
                counts['city'] += 1
            if 'name_ar_generated' in node:
                node.pop('name_ar_generated', None)
                counts['parked'] += 1
                if not node.get('name_ar') and not node.get('name_ar_absent'):
                    node['name_ar_absent'] = 'not_published'
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(doc)
    return counts


def a_carried_row_takes_the_reason_its_document_states(row):
    """A carried index entry copies the last published row, so a reason the document has since written never arrived.

    Owner 2026-12-15 10:34 Cairo (parent): 118 referee blocks were counted `missing` with "no written reason" on the
    served index while the per-match files behind them already said `not_published`. A carried row is never rebuilt,
    so the copy it makes of the previous index entry is the only `absent` map it ever has. It reads the reason its
    own document states and takes that one field; nothing else on the carried row moves.

    A document that says nothing leaves the row exactly as it was - this fills a blank, it does not invent one.
    """
    if not isinstance(row, dict):
        return {}
    absent = row.get('absent') if isinstance(row.get('absent'), dict) else {}
    if str(absent.get('referee') or '').strip():
        return {}
    path = str(row.get('file') or '')
    if not path:
        return {}
    full = path if os.path.isabs(path) else os.path.join(ROOT, path)
    try:
        with open(full, encoding='utf-8') as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return {}
    stated = str(((doc.get('absent') or {}).get('referee')) or '').strip()
    return {'referee': stated} if stated else {}


def carry_forward(prev_index, index_rows, prev_updated_at=None):
    """No entry that already exists is removed by a rebuild.

    A cycle that does not rebuild an entry - the fixture left the centre, or nothing
    was read for it - keeps the last published row instead of dropping it, and the row says it was carried so a
    stale entry is visible rather than silent. The per-match file it points at is left untouched by the same rule.
    """
    carried = sorted(mk for mk in (prev_index or {}) if mk not in index_rows)
    for mk in carried:
        # The row says which file it came from and when that file was written, so the
        # age of what the screen shows is a number rather than a boolean.
        row = dict(prev_index[mk],
                   carried_forward='this cycle did not rebuild this entry; the last published row is kept')
        # A carried row is published, so it takes the decided name like any other. The id is in the match_key, so
        # this needs no name matching, and a fixture that has finished is never read again: without this the old
        # spelling stays on the screen for good rather than until the next read. Measured 2026-12-11: four rows
        # (`أيوبسبور` twice, `ريزه سبور` twice) were still carrying the spelling the table decided against, on
        # fixtures from 04 and 06 December that no build will read again.
        ids = _ids_from_key(mk) or ()
        for _side, _tid in zip(('home', 'away'), ids):
            _field = _side + '_ar'
            _want = team_names.decided_name(_tid, row.get(_field))
            if _want:
                row[_field + '_renamed_from'] = row[_field]
                row[_field] = _want
        _stated = a_carried_row_takes_the_reason_its_document_states(row)
        if _stated:
            row['absent'] = dict(row.get('absent') or {}, **_stated)
        index_rows[mk] = carry_mark.mark(row, INDEX, prev_updated_at)
    return carried


def _ids_from_key(match_key):
    """The two team ids a match_key names, as `ys:` tokens, or None when the key is not that shape."""
    parts = str(match_key or '').split('|')
    if len(parts) >= 4 and parts[2].startswith('ys:') and parts[3].startswith('ys:'):
        return (parts[2], parts[3])
    return None


def _ids_of_centre_row(rec):
    """The pair a centre row keys, by id: the row's own team ids, or the ids its match_key names."""
    home, away = rec.get('home_team_id'), rec.get('away_team_id')
    if home and away:
        return ('ys:%s' % home, 'ys:%s' % away)
    return _ids_from_key(rec.get('match_key'))


def settle_ghosts(centre_rows, index_rows, carried):
    """A carried row the centre keys on another kickoff is removed when the centre keys the pair on another
    kickoff; a carried row whose pair the centre does not carry at all is kept and marked.

    The index published ريال أفيلا x ريال مدريد on 2026-12-15 while the centre
    carries the same two teams on 2026-12-17. A wrong date on the screen for the user's own team is worse than the
    match not being there, so a carried row whose pair the centre keys on another date leaves the index, its file
    goes with it, and both dates are written down. A carried row whose pair the centre does not carry at all is a
    match the centre is short of: it stays and says `centre_missing`. Nothing is removed on a count - every key
    is named in the index under `ghosts`.

    The served index carried two more pairs twice - ريال مدريد x خيتافي on
    2027-01-03 at both 14:00 and 15:15, and السويس بتروجيت x بيراميدز on 2026-12-09 and 2026-12-10 - while the
    centre carries each pair once. The date rule above could not see either: the first pair shares one date, so
    the carried row looked like it was on its own date, and the second pair's carried row spells the club
    `منتخب السويس بتروجت`, so the two rows never met by name. So the pair is matched by team id - the ids the
    centre row keys and the ids the carried key names - and a carried row whose pair the centre keys on a
    different key than its own is removed whatever the date says. A club's display name is not an identity; a
    team id is.
    """
    by_ids, by_names = {}, {}
    for rec in centre_rows or []:
        ids = _ids_of_centre_row(rec)
        if ids:
            by_ids.setdefault(ids, set()).add(str(rec.get('match_key') or ''))
        by_names.setdefault((rec.get('home_ar'), rec.get('away_ar')), set()).add(str(rec.get('date') or ''))
    dropped, missing = {}, {}
    for mk in carried or []:
        row = index_rows.get(mk) or {}
        fixture = '%s x %s' % (row.get('home_ar'), row.get('away_ar'))
        own = str(row.get('date') or str(row.get('kickoff_utc') or '')[:10] or str(mk).split('|')[0])
        ids = _ids_from_key(mk)
        centre_keys = {k for k in (by_ids.get(ids) or set()) if k} if ids else set()
        if centre_keys:
            if mk in centre_keys:
                continue
            dropped[mk] = {
                'read': dict(CENTRE_READ),
                'fixture': fixture, 'index_date': own, 'centre_keys': sorted(centre_keys),
                'centre_dates': sorted({k.split('|')[0] for k in centre_keys}),
                'rule': 'the centre keys these two teams on another kickoff, so this row is not that fixture and '
                        'the kickoff it carries would be shown for a match that is not at that time'}
            index_rows.pop(mk, None)
            continue
        dates = {d for d in (by_names.get((row.get('home_ar'), row.get('away_ar'))) or set()) if d}
        if dates and own not in dates:
            dropped[mk] = {
                'fixture': fixture, 'index_date': own, 'centre_dates': sorted(dates),
                'rule': 'the centre carries these two teams on another date, so this row is not that fixture and '
                        'the date it carries would be shown for a match that is not on that day'}
            index_rows.pop(mk, None)
        elif not dates:
            row['centre_missing'] = {
                'fixture': fixture,
                'rule': 'the centre carries no row for these two teams; the last published row is kept and marked '
                        'rather than deleting a match the centre is short of'}
            missing[mk] = row['centre_missing']
    return dropped, missing


def move_to_centre_keys(index_rows, docs, centre_rows, on_disk=None):
    """A row whose two teams the centre keys on another kickoff moves to the centre key instead of leaving.

    The read is kept and the key moves: the row keeps the values it was published with, `rekeyed_from` names the
    key it carried, its `kickoff_utc` follows the key the centre states for those two teams, and the document goes
    with it under the new key so the served file and the index row state the same match. A pair the centre keys
    more than once is not moved - two candidate keys is not a decision - and is named under `blocked` so
    `settle_ghosts` can apply its own written rule to it.
    """
    by_ids = {}
    for rec in centre_rows or []:
        ids = _ids_of_centre_row(rec)
        if ids:
            by_ids.setdefault(ids, []).append(rec)
    moved, blocked = {}, {}
    for mk in sorted(index_rows):
        ids = _ids_from_key(mk)
        if not ids:
            continue
        recs = [r for r in (by_ids.get(ids) or []) if str(r.get('match_key') or '')]
        if not recs:
            continue
        keys = {str(r.get('match_key')) for r in recs}
        if mk in keys:
            continue
        if len(keys) > 1:
            blocked[mk] = {
                'centre_keys': sorted(keys),
                'rule': 'the centre keys these two teams more than once, so no one key is the one this row '
                        'belongs to; the row is left where it is and is not moved'}
            continue
        rec = recs[0]
        new_key = str(rec.get('match_key'))
        if new_key in index_rows:
            blocked[mk] = {
                'centre_key': new_key,
                'rule': 'the centre key already carries a row of its own, so this row has nowhere to move that '
                        'would not overwrite a row built for that key'}
            continue
        row = dict(index_rows.pop(mk) or {})
        _from = row.get('rekeyed_from')
        row['rekeyed_from'] = ((list(_from) if isinstance(_from, list) else ([_from] if _from else []))
                               + [mk])
        kd, kt = (new_key.split('|') + ['', ''])[:2]
        row['date'] = kd
        _kick = str(rec.get('kickoff_utc') or '')
        if not _kick and kt and kt.upper() != 'NA':
            _kick = '%sT%s:00Z' % (kd, kt)
        if _kick:
            row['kickoff_utc'] = _kick
        row['match_key'] = new_key
        row['file'] = os.path.join(OUT_DIR, slug(new_key) + '.json')
        index_rows[new_key] = row
        doc = docs.pop(mk, None)
        if not isinstance(doc, dict) and on_disk is not None:
            doc = on_disk(mk)
        if isinstance(doc, dict):
            doc = dict(doc)
            doc['match_key'] = new_key
            doc['rekeyed_from'] = row['rekeyed_from']
            if row.get('kickoff_utc'):
                doc['kickoff_utc'] = row['kickoff_utc']
            docs[new_key] = doc
        moved[mk] = {
            'moved_to': new_key, 'fixture': '%s x %s' % (row.get('home_ar'), row.get('away_ar')),
            'rule': 'the centre keys these two teams on another kickoff; the row moves to that key and keeps the '
                    'read it was published with rather than leaving the index'}
    return moved, blocked


def mark_unwitnessed_goals(doc):
    """A goals block whose every row names no page is published, and the row says so.

    Nine rows carry a goals block whose every row has `source_urls: []`. The
    witness gate refuses a field that RETURNS without a witness; it does not refuse a block that was already
    published, and a goal with no witness is better than no goal, because the goal is what the screen is for. So
    the block stays and the row says it is unwitnessed - marked, never removed.
    """
    block = doc.get('goals')
    if not block:
        doc.pop('goals_witness', None)
        return None
    if block_witness(block):
        doc.pop('goals_witness', None)
        return None
    doc['goals_witness'] = {'state': 'none',
                            'rule': 'no row in this block names a page it was read from; the block is published '
                                    'because a goal without a witness is worth more to the screen than no goal'}
    return 'none'



def index_goals_witness():
    """The mark an index row carries when its goals block names no page.

    The row carried the string 'none', which is a placeholder in a rendered field - the
    gate reads it as "a value where a value belongs" (220 rows on the 00:52 index), and a reader cannot tell "no
    witness" from "a witness called none". The key stays so the field is visibly considered; its value is null.
    `doc['goals_witness']['state']` keeps the words, because that object is the record and not a rendered field.
    """
    return None


def same_fixture_key(rec, key):
    """Whether a value's own key names this row's fixture: its own key, or a legacy key of the same kickoff.

    A key with no time prefix in common is another fixture, whatever the centre's legacy list says.
    """
    if not key:
        return True
    own = rec.get('match_key') or ''
    if key == own:
        return True
    prefix = '|'.join(own.split('|')[:2])
    return key in (rec.get('legacy_keys') or []) and '|'.join(key.split('|')[:2]) == prefix


def pick_keyed(mapping, rec):
    """pick() that also returns the key the value was filed under, so the caller can check where it came from."""
    own = rec.get('match_key')
    keys = [own] + [k for k in (rec.get('legacy_keys') or []) if k and k != own]
    prefix = '|'.join((own or '').split('|')[:2])
    same = [k for k in keys if '|'.join(k.split('|')[:2]) == prefix]
    for k in same + [k for k in keys if k not in same]:
        if k in mapping:
            return k, mapping[k]
    return None, {}


def drop_foreign(rec, source, key, value):
    """(value, mismatch): a value filed under another fixture's key is dropped and the row says so.

    Enzo Maresca reached the Barcelona x Manchester City row from a page filed
    under manchester-city|leeds-united, so a coach was shown for a match it was never stated for. A value
    carries the key it came from; when that key is another fixture the value is not shown, and the row
    records key_mismatch with the key instead.
    """
    if not value or same_fixture_key(rec, key):
        return value, None
    return {}, {'source': source, 'key': key,
                'reason': 'the value was filed under another fixture key; a value born for one match is '
                          'not shown on another'}



def pick(mapping, rec):
    """The row's own key first, then the keys the centre moved away from.

    The files this screen joins (venue ref, filgoal pages, h2h, stats, events,
    live, lineups) are keyed by the old key until their own lanes catch up, and the centre lists those keys in
    legacy_keys. Reading only the current key would silently drop the venue, the referee, the h2h and the stats for
    277 matches: the screen would go blank while every file still holds the data.
    """
    own = rec.get('match_key')
    keys = [own] + [k for k in (rec.get('legacy_keys') or []) if k and k != own]
    # A legacy key can name a different fixture: the centre merged duplicate rows earlier and kept the other row's
    # key in legacy_keys (2026-12-20|16:00|ys:101745|ys:102049 carries 2027-01-08|17:00|raja-club-athletic|...).
    # Joining on that one gave the row another match's page, which is how a referee vanished. Keys for the same
    # kickoff come first, then the rest as a fallback.
    prefix = '|'.join((own or '').split('|')[:2])
    same = [k for k in keys if '|'.join(k.split('|')[:2]) == prefix]
    for k in same + [k for k in keys if k not in same]:
        if k in mapping:
            return mapping[k]
    return {}

def load(name, default=None):
    try:
        with open(os.path.join(ROOT, name), encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return default


def norm(s):
    """The comparison form of a name. The rule lives in `person_name`, which the centre lane reads too."""
    return person_name.norm(s)


def same_name(a, b):
    """True when two spellings are the same name: the same comparison form, or 0.8 similarity between two.

    A rule-built transliteration and a source-stated Arabic name rarely match character for character, so similarity
    decides, not equality. The rule itself is `person_name.same_name` (2026-12-15, parent: one matcher for a name,
    and the centre's own fold is gone). This name stays because the call sites here read as the question they ask.
    """
    return person_name.same_name(a, b)


def name_contains(a, b):
    """True when one name carries the other as whole words, after the same fold the gate uses.

    Measured 2026-12-10 on the seventy team blocks built from 365scores: thirteen of them name the same club
    at a different length (`Esteghlal FC Tehran` / `Esteghlal`, `Oldham` / `Oldham Athletic`) and the
    similarity bar refused all thirteen. The shorter name has to be four characters or more and the match
    has to land on word boundaries: `Sabah` inside `Sabah FK` is the same club, `Sab` inside `Sabah` is not
    a name match.
    """
    def words(s):
        # a hyphen joins two words of one name: `Al-Hussein SC` and `Al Hussein` are the same name and the
        # boundary test has to see the same word there on both sides
        return re.sub(r'\s+', ' ', re.sub(r'[-‐-―]+', ' ', norm(s or ''))).strip()

    na, nb = words(a), words(b)
    if not na or not nb:
        return False
    short, long_ = (na, nb) if len(na) <= len(nb) else (nb, na)
    if len(short) < 4:
        return False
    return re.search(r'(?<!\w)%s(?!\w)' % re.escape(short), long_) is not None


def name_gate(cp_name, tb_name):
    """Which path a team page's name takes through the club profile's name, or None when it takes none.

    A gate that accepts has to say what it accepted on: `same_name` is one spelling of one name,
    `containment` is one name inside the other. `STVV` against `St.Truiden` is neither - it is an
    abbreviation - so that block is refused rather than squeezed through.
    """
    if not cp_name or not tb_name:
        return None
    if same_name(cp_name, tb_name):
        return 'same_name'
    if name_contains(cp_name, tb_name):
        return 'containment'
    return None


def same_competition(a, b):
    """'الدوري السعودي' and 'الدوري السعودي للمحترفين' name one competition; 'كأس الرابطة المصرية'
    and 'الدوري المصري' do not. Containment or strong token overlap decides, never equality."""
    na, nb = norm(a), norm(b)
    if not na or not nb:
        return True
    if na in nb or nb in na:
        return True
    ta, tb = set(na.split()), set(nb.split())
    if not ta or not tb:
        return True
    return len(ta & tb) / float(len(ta | tb)) >= 0.5


def pv(source, url=None, read=None, **extra):
    d = {'source': source, 'source_url': url, 'read_at_utc': read}
    d.update({k: v for k, v in extra.items() if v not in (None, '')})
    return d


def slug(key):
    s = re.sub(r'[^A-Za-z0-9\u0600-\u06FF]+', '_', str(key)).strip('_').lower()
    return s[:150] or 'match'


def canon_stat_key(rec):
    """match_stats is keyed `date|HH:MM|ys:<id>|ys:<id>`; the centre's `canon` is that identity in ISO."""
    c = rec.get('canon') or ''
    m = re.match(r'(\d{4}-\d\d-\d\d)T(\d\d:\d\d)', c)
    if not m:
        return None
    parts = c.split('|')
    if len(parts) < 3:
        return None
    return '%s|%s|%s' % (m.group(1), m.group(2), '|'.join(parts[1:]))


def round_from_filgoal(header):
    """'الدوري الإنجليزي الممتاز - الأسبوع 14' -> ('الدوري الإنجليزي الممتاز', 'الأسبوع 14')."""
    if not header:
        return None, None
    parts = [p.strip() for p in header.split(' - ')]
    if len(parts) == 1:
        return parts[0], None
    return parts[0], ' - '.join(parts[1:])


_ROUND_WORDS = {norm(k): v for k, v in {
    'الأولى': 1, 'الأول': 1, 'الحادية': 11, 'الحادي': 11, 'الثانية': 2, 'الثاني': 2,
    'الثالثة': 3, 'الثالث': 3, 'الرابعة': 4, 'الرابع': 4, 'الخامسة': 5, 'الخامس': 5,
    'السادسة': 6, 'السادس': 6, 'السابعة': 7, 'السابع': 7, 'الثامنة': 8, 'الثامن': 8,
    'التاسعة': 9, 'التاسع': 9, 'العاشرة': 10, 'العاشر': 10, 'عشرة': 10, 'عشر': 10,
    'العشرون': 20, 'العشرين': 20, 'الثلاثون': 30, 'الثلاثين': 30,
    'الأربعون': 40, 'الأربعين': 40, 'الخمسون': 50, 'الخمسين': 50,
}.items()}


def round_number(text):
    """The round a label names, as a number, or None when the label carries no number.

    Two sources name the same round in different words - 'الأسبوع 14' and
    'الجولة 14', 'دور الـ32' and 'دور ال32', 'الجولة الرابعة عشرة' and 'الجولة 14'. Comparing the strings made
    every one of those a conflict: 69 of the 79 round disagreements on the 12:27 build were wording, and a field
    that shouts about wording is a field nobody reads when it shouts about the number. Arabic-Indic digits,
    ASCII digits and the ordinal words are read as the same number; a label with no number at all ('دور
    المجموعات', 'مرحلة الدوري') returns None and is compared as text.
    """
    if text is None:
        return None
    t = str(text).replace('\u0640', '')
    t = re.sub(r'[\u0660-\u0669]', lambda m: str(ord(m.group()) - 0x0660), t)
    t = re.sub(r'[\u06F0-\u06F9]', lambda m: str(ord(m.group()) - 0x06F0), t)
    m = re.search(r'\d+', t)
    if m:
        return int(m.group())
    words = norm(t).split()
    # 'الرابعة والعشرون' arrives as one word with the conjunction: the 'و' is not part of the number
    words = [w[1:] if w.startswith('و') and w[1:] in _ROUND_WORDS else w for w in words]
    nums = [_ROUND_WORDS[w] for w in words if w in _ROUND_WORDS]
    if not nums:
        return None
    if len(nums) >= 2:
        if nums[1] == 10 and nums[0] <= 10:      # الرابعة عشرة -> 14
            return nums[0] + 10
        if nums[1] >= 20:                        # الرابعة والعشرون -> 24
            return nums[0] + nums[1]
    return nums[0]


def same_round(a, b):
    """Two round labels are the same round when they name the same number, or are the same text."""
    na, nb = round_number(a), round_number(b)
    if na is not None and nb is not None:
        return na == nb
    return norm(a) == norm(b)


def record_conflict_beside_the_value(doc):
    """Say, next to the value the row publishes, that another source stated something else.

    Owner 2026-12-11 (parent): two sources that disagree are not a spelling to unify and not a choice to make - the
    value stays as its own source states it, and the disagreement is written down where a reader of that value
    finds it. 64 rows carried the disagreement in `conflicts` alone, which sits beside no value: the screen showed
    a round and nothing on the row said another page called that round something else. One sentence per
    conflicted field, built from the entries already recorded, and no value is changed.

    A record about a value, not a value: `field_values` skips these keys, so the sentence going away when the
    sources agree is not a published field going missing.
    """
    written = 0
    for entry in doc.get('conflicts') or []:
        if not isinstance(entry, dict):
            continue
        field = str(entry.get('field') or '')
        values = [v for v in (entry.get('values') or []) if isinstance(v, dict) and v.get('value')]
        if not field or len(values) < 2:
            continue
        parent = doc
        for part in field.split('.')[:-1]:
            parent = parent.get(part) if isinstance(parent, dict) else None
            if not isinstance(parent, dict):
                break
        if not isinstance(parent, dict):
            continue
        leaf = field.split('.')[-1]
        node = parent.get(leaf)
        published = node.get('value') if isinstance(node, dict) else node
        chosen = next((v for v in values if str(v.get('value')) == str(published)), values[0])
        others = [v for v in values if v is not chosen and str(v.get('value')) != str(chosen.get('value'))]
        if not others:
            continue
        said = '; '.join('%s states "%s"%s' % (
            v.get('source') or 'another source', v.get('value'),
            (' (read %s)' % v['read_at_utc']) if v.get('read_at_utc') else '') for v in others)
        # A source named "published <file>" reads as "published as published <file> states it" otherwise.
        name = str(chosen.get('source') or 'its source')
        if name.startswith('published '):
            name = name[len('published '):]
        sentence = ('published as %s states it; %s - the two were left as they are and not merged'
                    % (name, said))
        if isinstance(node, dict):
            node['conflict_note'] = sentence
        else:
            parent['%s_conflict' % leaf] = sentence
        written += 1
    return written


def note_conflict(doc, field, chosen, candidates, same=None):
    """Every other source that named this field differently goes into `conflicts`, with its own source.

    The row publishes one value by the existing priority, and the sources that
    said something else were compared only against one of the others - the round was not compared at all, and the
    ysscores and centre statements of a venue or a referee were never looked at. A disagreement that is computed
    and then dropped is worse than one never computed: the row then reads as if every source agreed. Two spellings
    of one name are not a disagreement (`same_name`), and a value already recorded for this field is not written
    twice. The published value is never changed here: this records, it does not choose.
    """
    if not isinstance(chosen, dict) or not str(chosen.get('value') or '').strip():
        return 0
    # A round is compared as a token, not by similarity - `same_name` reads
    # 'الأسبوع 14' and 'الأسبوع 15' as the same label at its 0.8 ratio, and the number is the whole value.
    same = same or (lambda a, b: same_name(a, b))
    have = set()
    for _c in (doc.get('conflicts') or []):
        if isinstance(_c, dict) and _c.get('field') == field:
            for _v in (_c.get('values') or []):
                if isinstance(_v, dict) and _v.get('value'):
                    have.add(str(_v['value']))
    added = 0
    for cand in candidates or []:
        if not isinstance(cand, dict):
            continue
        val = str(cand.get('value') or '').strip()
        if not val or val in have or same(val, chosen['value']):
            continue
        entry = {k: cand.get(k) for k in ('value', 'source', 'source_url', 'read_at_utc', 'note')
                 if cand.get(k)}
        doc.setdefault('conflicts', []).append({'field': field, 'values': [dict(chosen), entry]})
        have.add(val)
        added += 1
    return added


def build_venue(rec, lu, vr, fg, pr=None):
    """Venue from every source that stated a part of it, each part with its own provenance."""
    v = {}
    prov = {}
    sources = []
    # FotMob: Latin name, city, capacity, country
    fm = lu.get('venue') or vr or None
    if fm:
        url = lu.get('source_url') or vr.get('source_url')
        read = lu.get('read_at_utc') or vr.get('read_at_utc')
        if fm.get('name') or fm.get('stadium'):
            v['name_latin'] = fm.get('name') or fm.get('stadium')
            prov['name_latin'] = pv(S_FOTMOB_MATCH, url, read)
        if fm.get('name_ar') or fm.get('stadium_ar') or fm.get('name_ar_source') == 'missing':
            _ar = fm.get('name_ar') or fm.get('stadium_ar')
            _src = fm.get('name_ar_source') or fm.get('stadium_ar_source')
            if _src == 'generated' or not _ar:
                # no source stated an Arabic name for this ground, and this build does not write one: the block
                # says so rather than carrying a transliteration of the Latin.
                # a name built by rule is not a name: the Latin one is published and the Arabic says it is not
                # published. The rule-built spelling is not written at all - a field that exists gets drawn, and
                # "ملعب إيل ماهالا" is a transliteration of "El Mahalla", not the stadium's Arabic name.
                v['name_ar_absent'] = 'not_published'
            else:
                v['name_ar'] = _ar
                v['name_ar_source'] = _src
                prov['name_ar'] = pv(S_FOTMOB_MATCH, url, read)
        if fm.get('city'):
            v['city'] = fm['city']
            prov['city'] = pv(S_FOTMOB_MATCH, url, read)
        if fm.get('city_ar'):
            v['city_ar'] = fm['city_ar']
            v['city_ar_source'] = fm.get('city_ar_source') or 'generated'
        if fm.get('country'):
            v['country'] = fm['country']
            prov['country'] = pv(S_FOTMOB_MATCH, url, read)
        if fm.get('capacity'):
            v['capacity'] = fm['capacity']
            prov['capacity'] = pv(S_FOTMOB_MATCH, url, read)
        sources.append({'source': S_FOTMOB_MATCH, 'source_url': url, 'read_at_utc': read})
    # filgoal: source-stated Arabic venue + its country
    if fg.get('venue_ar'):
        ar = fg['venue_ar']
        if v.get('name_ar') and v.get('name_ar_source') != 'generated' and not same_name(ar, v['name_ar']):
            pass  # a real disagreement: left for the conflicts list by the caller
        elif not v.get('name_ar') or v.get('name_ar_source') == 'generated':
            v['name_ar'] = ar
            v['name_ar_source'] = 'source'
            prov['name_ar'] = pv(S_FILGOAL, fg.get('source_url'), fg.get('read_at_utc'))
        if fg.get('venue_country_ar') and not v.get('country'):
            v['country'] = fg['venue_country_ar']
            prov['country'] = pv(S_FILGOAL, fg.get('source_url'), fg.get('read_at_utc'))
        sources.append({'source': S_FILGOAL, 'source_url': fg.get('source_url'),
                        'read_at_utc': fg.get('read_at_utc')})
    if pr and pr.get('venue_ar') and (not v.get('name_ar') or v.get('name_ar_source') == 'generated'):
        v['name_ar'] = pr['venue_ar']
        v['name_ar_source'] = 'source'
        prov['name_ar'] = pv(S_YS, pr.get('source_url'), pr.get('read_at_utc'))
        sources.append({'source': S_YS, 'source_url': pr.get('source_url'),
                        'read_at_utc': pr.get('read_at_utc')})
    cp = rec.get('stadium_ar_provenance') or {}
    if (rec.get('stadium_ar') and cp.get('name_source') != 'generated'
            and (not v.get('name_ar') or v.get('name_ar_source') == 'generated')):
        # a name a page stated beats a name this build wrote. Measured on the served feed (1,425 rows, 2026-12-10):
        # 363 rows published a rule-built Arabic stadium name, and 92 of them had a stated one sitting in the
        # centre, unread, because the branch below only ran when the whole venue block was empty - so the rule won
        # over the source by accident of ordering.
        v['name_ar'] = rec['stadium_ar']
        v['name_ar_source'] = 'source'
        latin_source = (prov.get('name_latin') or {}).get('source_url')
        if str(cp.get('source_url') or '').startswith('https://') and cp.get('read_at_utc') \
                and not publish_guard.is_banned_source(cp['source_url']) \
                and publish_guard.is_banned_source(latin_source or ''):
            v.pop('name_latin', None)
            prov.pop('name_latin', None)
        v.pop('name_ar_absent', None)
        prov['name_ar'] = pv(S_CENTRE, cp.get('source_url'), cp.get('read_at_utc'),
                             note=('the centre publishes this name with the page it was read off'
                                   if cp.get('source_url') else
                                   'the page this name came from is not recorded in the centre'))
        sources.append({'source': S_CENTRE, 'source_url': cp.get('source_url'),
                        'read_at_utc': cp.get('read_at_utc')})
    if not v and rec.get('stadium_ar'):
        # the centre records the page behind a stadium it publishes. This lane used to take the name and say nothing
        # was recorded, which was true before the centre carried the page and is not true now.
        if cp.get('name_source') == 'generated':
            # the centre built this spelling by rule: it is not a name a page stated, so it is not published.
            # The Latin name and the state are what the row carries, same as a generated name from a page read.
            v = {'name_ar_absent': 'not_published'}
        else:
            v = {'name_ar': rec['stadium_ar'],
                 'name_ar_source': 'source'}
        prov['name_ar'] = pv(S_CENTRE, cp.get('source_url'), cp.get('read_at_utc'),
                             note=('the centre publishes this name with the page it was read off'
                                   if cp.get('source_url') else
                                   'the page this name came from is not recorded in the centre'))
        sources.append({'source': S_CENTRE, 'source_url': cp.get('source_url'),
                        'read_at_utc': cp.get('read_at_utc')})
    if not v:
        return None
    # the city, on the same contract as the ground's own name: the Arabic when a source states it, the reason it
    # is not there when none does, and never a spelling this build wrote. It had neither field before, so a block
    # could carry a city in Latin and no word about why it had no Arabic.
    if v.get('city_ar'):
        if v.get('city_ar_source') == 'generated':
            v.pop('city_ar')
            v.pop('city_ar_source', None)
            v['city_ar_absent'] = 'not_published'
    elif v.get('city') and not v.get('city_ar_absent'):
        v['city_ar_absent'] = 'no_source_states_it'
    for k in ('name_latin', 'name_ar', 'name_ar_source', 'name_ar_absent', 'city', 'city_ar',
              'city_ar_source', 'city_ar_absent', 'country', 'capacity'):
        if k != 'name_latin' or k in prov:
            v.setdefault(k, None)
    v['provenance'] = prov
    v['sources'] = sources
    return v


def referee_facts(lu, vr):
    """Two shapes: the lineup page gives a referee object, the staged venue read gives flat fields."""
    r = lu.get('referee')
    if isinstance(r, dict) and (r.get('name') or r.get('name_ar')):
        return {'name_latin': r.get('name') or r.get('name_latin'), 'name_ar': r.get('name_ar'),
                'name_ar_source': r.get('name_ar_source'), 'country': r.get('country'),
                'source_url': lu.get('source_url'), 'read_at_utc': lu.get('read_at_utc')}
    if isinstance(vr, dict) and (vr.get('referee') or vr.get('referee_ar')):
        return {'name_latin': vr.get('referee') if isinstance(vr.get('referee'), str) else None,
                'name_ar': vr.get('referee_ar'), 'name_ar_source': vr.get('referee_ar_source'),
                'country': None, 'source_url': vr.get('source_url'), 'read_at_utc': vr.get('read_at_utc')}
    return None


_REF_AR = None


def _ref_key(name):
    """The lookup key for a Latin name: punctuation and accents out, one space between words.

    Accents are stripped by decomposition, not left to the punctuation sweep: a name written "Jöllenbeck" on the
    page that states it and "Jollenbeck" on the page that names the fixture is one person, and a key that turned
    the umlaut into a space would answer nothing for the second.
    """
    k = unicodedata.normalize('NFD', str(name or '').strip().lower())
    k = ''.join(c for c in k if not unicodedata.combining(c))
    k = re.sub(r'[^a-z0-9\u0600-\u06FF ]+', ' ', k)
    return re.sub(r'\s+', ' ', k).strip()


def ref_ar_table():
    """The curated referee Arabic table, loaded once. It is the only place a referee's Arabic can
    come from besides a page read on the fixture itself.

    Indexed by the name each entry carries as well as by its own key. A key is written once, by hand or by a
    builder, and a name can carry a dot ("A. Calzavara") or an accent ("Clément Turpin") that the lookup folds
    away - so a table keyed only by the stored spelling answers None for a name the table states. Five entries in
    the published table were in that state on 2026-12-11: written with their accents, and never found.
    """
    global _REF_AR
    if _REF_AR is None:
        doc = load('data/referee_names_ar.json', {}) or {}
        entries = doc.get('entries') or {}
        index = {}
        for k, v in entries.items():
            if not isinstance(v, dict):
                continue
            index.setdefault(_ref_key(k), v)
            if v.get('name_latin'):
                index.setdefault(_ref_key(v['name_latin']), v)
        _REF_AR = index
    return _REF_AR


def ref_ar_lookup(name_latin):
    if not name_latin:
        return None
    k = _ref_key(name_latin)
    e = ref_ar_table().get(k)
    if not e or not e.get('name_ar') or e.get('state') == 'conflict':
        return None
    if (e.get('name_ar_source') or '').strip() != 'source':
        # Owner rule 2026-12-12 (parent): only a spelling a source stated reaches the screen. A transliteration stays
        # in the table as the record of what was refused and is never handed to the build as a name.
        return None
    return e


_COACH_AR = None


def coach_ar_table():
    """The curated coach Arabic table, loaded once, on the referee table's contract.

    A coach is not a player: the player map answers how a Latin string is written in Arabic, which is right for a
    name it holds and no claim at all for a coach it does not. This table is where a coach's own spelling is kept -
    stated by the page that named him, or reviewed by a person - so the build never has to build one. Only a page
    that states both the Latin and the Arabic of the same coach contributes a row: a match page names the coach of
    that match while a team page names whoever is in charge now, and on 2026-12-11 pairing the two had Adolf
    Hutter carrying Albert Riera's Arabic.
    """
    global _COACH_AR
    if _COACH_AR is None:
        doc = load('data/coach_names_ar.json', {}) or {}
        index = {}
        for k, v in (doc.get('entries') or {}).items():
            if not isinstance(v, dict):
                continue
            index.setdefault(_ref_key(k), v)
            if v.get('name_latin'):
                index.setdefault(_ref_key(v['name_latin']), v)
        _COACH_AR = index
    return _COACH_AR


def coach_ar_lookup(name_latin):
    if not name_latin:
        return None
    e = coach_ar_table().get(_ref_key(name_latin))
    if not e or not e.get('name_ar'):
        return None
    return e


LAYER_MATCH_SCORE_EXACT = 2.0


def layer_names_the_referee(row):
    """True when the channel lane's row for this fixture is a page read that names the referee.

    `match_score` says how well the lane matched the page to the fixture: 2.0 is both team names matched, and
    anything under it is a page that might be a different fixture. The referee is a person's name, so a close
    match is refused rather than published: a wrong name here is worse than no name.
    """
    if not isinstance(row, dict):
        return False
    score = row.get('match_score')
    return bool(row.get('referee')) and score is not None and score >= LAYER_MATCH_SCORE_EXACT


def build_referee(rec, lu, vr, fg, yp, ymid, ys_read, layer=None, ef=None):
    r, prov, sources = {}, {}, []
    fm = referee_facts(lu, vr)
    if fm:
        if fm.get('name_latin'):
            r['name_latin'] = fm['name_latin']
            prov['name_latin'] = pv(S_FOTMOB_MATCH, fm.get('source_url'), fm.get('read_at_utc'))
        if fm.get('name_ar'):
            r['name_ar'] = fm['name_ar']
            r['name_ar_source'] = fm.get('name_ar_source')
            prov['name_ar'] = pv(S_FOTMOB_MATCH, fm.get('source_url'), fm.get('read_at_utc'))
        if fm.get('country'):
            r['country'] = fm['country']
            prov['country'] = pv(S_FOTMOB_MATCH, fm.get('source_url'), fm.get('read_at_utc'))
        sources.append({'source': S_FOTMOB_MATCH, 'source_url': fm.get('source_url'),
                        'read_at_utc': fm.get('read_at_utc')})
    if (fg.get('aux') or {}).get('referee'):
        if not r.get('name_ar') or r.get('name_ar_source') == 'generated':
            r['name_ar'] = fg['aux']['referee']
            r['name_ar_source'] = 'source'
            prov['name_ar'] = pv(S_FILGOAL, fg.get('source_url'), fg.get('read_at_utc'))
        sources.append({'source': S_FILGOAL, 'source_url': fg.get('source_url'),
                        'read_at_utc': fg.get('read_at_utc')})
    if (not r.get('name_ar') and layer_names_the_referee(layer)
            and layer_read_is_from_the_match_day(layer, rec.get('match_key'))
            and not rec.get('referee_ar') and not ref_ar_lookup(r.get('name_latin'))):
        # the lane read this page itself, so the citation is the row's own url and read time - a url rebuilt from
        # the id is not what was read. It is tried before the file built from the same lane, because the file is
        # that lane's output on the day it was built and the row is what it read this cycle. It fills a gap and
        # nothing else: a name the centre already publishes, or a spelling the curated table states, stands.
        r['name_ar'] = layer['referee']
        r['name_ar_source'] = 'source'
        r['name_ar_via'] = 'channel_ys_layer.json'
        prov['name_ar'] = pv(S_YS, layer.get('url'), layer.get('fetched_at'))
        sources.append({'source': S_YS, 'source_url': layer.get('url'),
                        'read_at_utc': layer.get('fetched_at')})
    # 2026-12-11 (parent): the page's Arabic name fills a gap AND replaces a spelling built by rule. It used to fill
    # only when `name_ar` was empty, and a rule-built spelling is not empty - so on 126 documents the page's stated
    # Arabic lost to a transliteration that the naming rule then withdrew at the end of this function, and the row
    # published with no Arabic referee at all. The curated table below already replaces a generated spelling; the
    # page that states the name is at least as good a witness as the table.
    if (not r.get('name_ar') or r.get('name_ar_source') == 'generated') and yp.get('referee'):
        r['name_ar'] = yp['referee']
        r['name_ar_source'] = 'source'
        prov['name_ar'] = pv(S_YS, yp.get('read_url') or ('https://www.ysscores.com/ar/match/%s/x' % ymid),
                             ys_read)
        sources.append({'source': S_YS, 'source_url': yp.get('read_url') or ('https://www.ysscores.com/ar/match/%s/x' % ymid),
                        'read_at_utc': ys_read})
    tab = ref_ar_lookup(r.get('name_latin')) if r else None
    if tab and (not r.get('name_ar') or r.get('name_ar_source') == 'generated'):
        # the rule-built spelling the table replaces is dropped, not carried: the table states the name, and a
        # second spelling built by rule beside it is the same invented value in a quieter place.
        r['name_ar'] = tab['name_ar']
        r['name_ar_source'] = tab.get('name_ar_source') or 'source'
        r['name_ar_via'] = 'data/referee_names_ar.json'
        prov['name_ar'] = pv(tab.get('source') or S_REF_TABLE, tab.get('source_url'),
                             tab.get('read_at_utc'),
                             note='stated for this referee on the page listed, carried in from the curated table')
        sources.append({'source': tab.get('source') or S_REF_TABLE, 'source_url': tab.get('source_url'),
                        'read_at_utc': tab.get('read_at_utc')})
    if not r and rec.get('referee_ar'):
        # the centre records the page behind a referee it publishes, and whether the page stated the Arabic or the name
        # was built from the Latin. This lane used to claim 'source' and say nothing was recorded, which was true
        # before the centre carried the page and is not true now.
        cp = rec.get('referee_ar_provenance') or {}
        r = {'name_ar': rec['referee_ar'],
             'name_ar_source': 'generated' if cp.get('name_source') == 'generated' else 'source'}
        prov['name_ar'] = pv(S_CENTRE, cp.get('source_url'), cp.get('read_at_utc'),
                             note=('the centre publishes this name with the page it was read off'
                                   if cp.get('source_url') else
                                   'the page this name came from is not recorded in the centre'))
        sources.append({'source': S_CENTRE, 'source_url': cp.get('source_url'),
                        'read_at_utc': cp.get('read_at_utc')})
    if ef:
        # The Egyptian FA's referees committee states the crew for each match of a day in one article, hours before
        # the whistle: measured 2026-12-13, the Friday 11/12 article was published 00:50 for 14:30 kickoffs. It is the
        # official appointment, so its crew rides on the row whenever it names this match - the referee only when no
        # page has already stated one, because a stated spelling is a stated spelling and this must not churn a value
        # another source already put on the row. The crew fields are the part no other source we read states at all.
        crew = {k: ef.get(k) for k in ('assistants', 'fourth', 'var', 'assessor', 'observer') if ef.get(k)}
        if crew:
            r['crew'] = crew
            prov['crew'] = pv(S_EFA, ef.get('source_url'), ef.get('read_at_utc'))
        if not r.get('name_ar') and ef.get('referee'):
            r['name_ar'] = ef['referee']
            r['name_ar_source'] = 'source'
            r['name_ar_via'] = 'data/efa_referee_appointments.json'
            prov['name_ar'] = pv(S_EFA, ef.get('source_url'), ef.get('read_at_utc'))
        sources.append({'source': S_EFA, 'source_url': ef.get('source_url'),
                        'read_at_utc': ef.get('read_at_utc')})
    if not r:
        return None
    # NAMING RULE: for a person, Arabic only when a source states it. A
    # rule-built spelling ("ميتشايل أوليفير" for Michael Oliver) is an invented value, so it is kept
    # out of name_ar and left on the record as name_ar_generated for anyone who wants to see it.
    if r.get('name_ar') and r.get('name_ar_source') in ('generated', 'transliteration'):
        # a person's Arabic name comes from a source or it is not published. The rule-built spelling is dropped
        # rather than carried beside the Latin name: a field that exists gets drawn, and a transliteration of
        # "Michael Oliver" is not his name.
        r.pop('name_ar')
        # the marker goes with the name: `name_ar_source: "generated"` on a row that publishes no name reads as a
        # generated name still on the row, and the count of those is how this close is measured.
        r.pop('name_ar_source', None)
        r['name_ar_absent'] = 'not_published'
        prov.pop('name_ar', None)
    r['provenance'] = prov
    r['sources'] = sources
    return r


def build_coach(fg_name, fg, tb_coach, tb, photos=None):
    """The coach named for this match beats the team page's, and Arabic stated by a source beats
    Arabic built by rule. Both stay on the record."""
    # A coach is time-specific, so the route that named him is recorded. A page about
    # this match knows who was in charge that day; a team overview page knows who is in charge now. Without the
    # label nobody can tell later which of the two a row carries.
    out = {}
    if fg_name:
        out['name_ar'] = fg_name
        out['name_ar_source'] = 'source'
        out['provenance'] = {'name_ar': pv(S_FILGOAL, fg.get('source_url'), fg.get('read_at_utc'))}
        out['sources'] = [{'source': S_FILGOAL, 'source_url': fg.get('source_url'),
                           'read_at_utc': fg.get('read_at_utc')}]
    if tb_coach and (tb_coach.get('name_latin') or tb_coach.get('name_ar')):
        out['name_latin'] = tb_coach.get('name_latin')
        out.setdefault('provenance', {})['name_latin'] = pv(
            S_FOTMOB_TEAM, tb.get('source_url'), tb.get('read_at_utc'))
        out.setdefault('sources', []).append({'source': S_FOTMOB_TEAM, 'source_url': tb.get('source_url'),
                                              'read_at_utc': tb.get('read_at_utc')})
        if not out.get('name_ar'):
            # owner rule 2026-12-11 (parent): no Latin name on the screen. The coach table states how this coach
            # is written in Arabic - stated by the page that named him or reviewed by a person - and it is asked
            # before the player map, because a spelling kept for this coach beats one kept for a player who
            # happens to share the string. The map answers how this Latin string is written in Arabic; it is not a
            # claim that the coach is a player of that name (player_entry's docstring draws the same line). A name
            # neither holds leaves the coach in Latin and says so.
            _tab_ar = coach_ar_lookup(out.get('name_latin'))
            if _tab_ar:
                out['name_ar'] = _tab_ar['name_ar']
                out['name_ar_source'] = _tab_ar.get('name_ar_source') or 'source'
                out['name_ar_via'] = 'data/coach_names_ar.json'
                out.setdefault('provenance', {})['name_ar'] = pv(
                    _tab_ar.get('source') or S_COACH_NAMES, _tab_ar.get('source_url'),
                    _tab_ar.get('read_at_utc'),
                    note='stated for this coach on the page listed, or reviewed, and carried in from the curated table')
                out.setdefault('sources', []).append({'source': _tab_ar.get('source') or S_COACH_NAMES,
                                                      'source_url': _tab_ar.get('source_url'),
                                                      'read_at_utc': _tab_ar.get('read_at_utc')})
            if not _tab_ar:
                # 2026-12-12 (parent): the map answers how this Latin string is written in Arabic, and a coach
                # whose Arabic came from a PLAYER table has to say so on the row: `name_ar_from_latin_map` is the
                # difference between "the source wrote this for the coach" and "this is the Arabic of a player who
                # shares the string". The match must be the whole Latin name against exactly one entry - a folded
                # or ambiguous match is no match, so a coach called «أحمد» never becomes a player called «أحمد».
                _map_ar, _map_how = names_guard.load().resolve(out.get('name_latin') or '')
                _map_ar = (_map_ar or {}).get('ar') if _map_how == 'exact' else None
                if _map_ar:
                    out['name_ar'] = _map_ar
                    out['name_ar_source'] = 'curated'
                    out['name_ar_matched_by'] = 'player_names_ar.json'
                    out['name_ar_from_latin_map'] = True
                    out.setdefault('provenance', {})['name_ar'] = pv(S_PLAYER_NAMES, None, None)
                elif tb_coach.get('name_ar_source') == 'generated':
                    # same rule as the referee: a person's Arabic name is never rule-built, and the rule-built
                    # spelling is not carried on the record either
                    out['name_ar_absent'] = 'not_published'
                else:
                    out['name_ar'] = tb_coach.get('name_ar')
                    out['name_ar_source'] = tb_coach.get('name_ar_source')
                    out['provenance']['name_ar'] = pv(S_FOTMOB_TEAM, tb.get('source_url'), tb.get('read_at_utc'))
        else:
            out['name_ar_alternate'] = {'value': tb_coach.get('name_ar'),
                                        'name_ar_source': tb_coach.get('name_ar_source'),
                                        'source': S_FOTMOB_TEAM}
    # the photo comes from the team page read that also gave us the coach's id, and only when the
    # image answered 200 - a URL that renders a broken tile is not a photo
    if photos:
        ph = photos.get('photo')
        if ph and photos.get('photo_ok'):
            out['photo'] = ph
            out.setdefault('provenance', {})['photo'] = pv(S_FOTMOB_TEAM, photos.get('source_url'),
                                                           photos.get('read_at_utc'))
            out.setdefault('sources', []).append({'source': S_FOTMOB_TEAM,
                                                  'source_url': photos.get('source_url'),
                                                  'read_at_utc': photos.get('read_at_utc')})
    if out.get('name_ar') or out.get('name_latin'):
        out['source_kind'] = coach_route(FILGOAL_PUBLISHER) if fg_name else ROUTE_TEAM_OVERVIEW
        # Owner rule 2026-12-12 (parent): a coach read off a team overview page is whoever is in charge now, not the
        # man who took this match, so the row has to say which route it came by. The label is the guard - the screen
        # reads `coach_source` and decides what it may claim - and the name stays on the row either way: a team page
        # states a real manager, and an empty cell would throw that away. `coach_absent` is only for a cell with no
        # name at all. The label is written only on a cell that carries a name: a cell holding nothing but a source
        # is a cell the guard would have to explain, and the feed refused the whole write over exactly that.
        _lat = (out.get('provenance') or {}).get('name_latin') or {}
        # the record is an object now: {was, host_removed, reason, at}. `was` is the path with the host cut off,
        # which still says /match/ or /teams/, and that is the only thing this line asks of it.
        _rec = _lat.get('value_source_banned_was')
        _lat_url = ((_rec.get('was') if isinstance(_rec, dict) else _rec) or _lat.get('source_url') or '')
        out['coach_source'] = ('match_page' if '/match/' in _lat_url else
                               'team_page' if '/teams/' in _lat_url else 'unrecorded')
    return out or None


def form_block(form, source_url, read_at, team_ar, team_latin=None):
    """The last-five block, with the opponent and the venue read off the team's own name.

    The side test compared the row's `home` - a Latin name off the FotMob team page
    (`team_blocks/<id>.json` carries `name_latin` and no `name_ar`) - against the fixture's Arabic team name, so it
    was false on every row: a team's home games came out with the team itself as the opponent and the venue as
    `away`. 2509 of 7252 served form rows across 553 of 1167 fixtures carried that. The Latin name travels with the
    block, so the test asks both names and a row is only ever called `away` when neither one matches.
    """
    if not form:
        return None

    def is_us(name):
        if not name:
            return False
        if team_ar and norm(name) == norm(team_ar):
            return True
        return bool(team_latin) and norm(name) == norm(team_latin)

    rows = []
    for f in form[:5]:
        home, away = f.get('home'), f.get('away')
        at_home = is_us(home)
        rows.append({
            'date': f.get('date'),
            'result': f.get('result'),
            'score': f.get('score'),
            'opponent': away if at_home else home,
            'venue': 'home' if at_home else 'away',
            'competition': f.get('tournament'),
            'source_url': f.get('match_url'),
        })
    if not rows:
        return None
    return {'last5': rows, 'source': S_FOTMOB_TEAM, 'source_url': source_url, 'read_at_utc': read_at}


def h2h_label_gate():
    """The declared country of every Arabic competition name, and the country of every club.

    Read once per process from competition_country.json and team_country.json - the two files that already
    own these facts - so this guard cannot drift into a third opinion about where a competition belongs.
    """
    global _H2H_GATE
    try:
        return _H2H_GATE
    except NameError:
        pass
    declared, countries = {}, {}
    try:
        import build_match_h2h_ar as _ar
        declared, countries = _ar.load_competition_country(), _ar.load_team_countries()
    except Exception:
        declared, countries = {}, {}
    _H2H_GATE = (declared, countries)
    return _H2H_GATE


def h2h_label_verdict(label, home_id, away_id):
    """Whether a competition label can be true for these two clubs.

    A label that names one country's competition on a meeting between two clubs
    of another country is a lie on the screen, and the carry pass was publishing one on every cycle
    because the previous file had it. Three answers, and only one of them lets a label print: 'ok' when
    both clubs sit in the country the name belongs to (or in a country its `also_allowed` list covers),
    'contradicted' when they do not, and 'unjudged' when the gate does not know the competition or the
    clubs - an unknown country is not a pass, but it is also not evidence against.
    """
    if not label:
        return 'unjudged', None
    declared, countries = h2h_label_gate()
    entry = declared.get(label)
    if not entry:
        return 'unjudged', None
    country, also = entry
    allowed = {country} | set(also or ())
    hc = countries.get(str(home_id)) if home_id is not None else None
    ac = countries.get(str(away_id)) if away_id is not None else None
    if not hc or not ac:
        return 'unjudged', None
    if hc in allowed and ac in allowed:
        return 'ok', None
    why = ('the label %r belongs to %s and the two clubs sit in %s / %s'
           % (label, country, hc, ac))
    return 'contradicted', why


def h2h_block_stated(block):
    """An empty head-to-head block says why it is empty, in one sentence, and never in two.

    `matches: []` beside nothing else reads as "there are meetings and the build failed to print them". Three facts
    are different and each gets its own sentence: the two clubs have never met; the source states meetings that name
    only one side, so no row can be printed; the source counts finished meetings this build could not read a row
    from. A block that already carries a sentence is returned unchanged - `unreadable_reason` counts as one - and a
    block carrying two is cut back to one, because two sentences for one empty list can contradict each other.
    """
    if not isinstance(block, dict):
        return None
    if block.get('matches') or []:
        return block
    # Owner 2026-12-10 (parent relaying the voice note): "البلوك يظهر لما فيه مواجهات بس". An empty block used to be
    # published with a sentence saying why it was empty, and a sentence over `matches: []` is still a card holding
    # space for a fact that is not there. So an empty block is not published at all: `h2h_absence()` writes the
    # reason to `absent.h2h`, and the card with no meetings does not exist.
    return None


def h2h_absence(block, source_read=None):
    """Why there is no head-to-head block this cycle, in one code, for `absent.h2h`.

    Call this only when no block was published. The three facts the old empty block spelled out on the card are
    still recorded, one level down and in one word: `no_meetings` (the two clubs have never met), `rows_unreadable` (the source states meetings that name only
    one side), `not_read` (the source counts finished meetings this build could not read a row from). None means the
    question does not apply: the row is not a dict at all.

    2026-12-13 (parent): `no_meetings` was covering two different facts. A shard from 365scores or ESPN carries no
    `h2h` field at all - measured on the served index, all 115 of the 379 finished rows carrying `no_meetings` had a
    shard with no such key - so the row said "the clubs never met" about a question nobody asked. `source_read` is
    False when the fixture has no entry in `match_h2h.json`, the one source that carries the field: that is
    `source_has_no_h2h_field`, an absent source, not an absent fact. None keeps the older answers for a caller that
    does not say.
    """
    if not isinstance(block, dict):
        return None
    if int(block.get('unreadable_rows') or 0):
        return 'rows_unreadable'
    if block.get('matches') or []:
        # the row carried meetings and still produced no block: every one of them named a side in neither script,
        # which is the only way a list of rows reaches here without a block being published
        return 'rows_unreadable'
    if int(block.get('finished_matches') or 0):
        return 'not_read'
    # a block that got this far carries no meetings, no unreadable rows and no count - so the only thing that can
    # still tell the two apart is whether a source that carries the field was read for the fixture at all.
    if source_read is False:
        return 'source_has_no_h2h_field'
    return 'no_meetings'


def carry_h2h_provenance(doc, feed_entry):
    """A carried head-to-head block takes the provenance the feed carries for it. Returns True when it moved.

    2026-12-11 (parent 12:21Z). Measured on 2026-12-14|18:00|ys:101745|ys:139526: the published block carried its
    row and `source: match_h2h.json` with source_url null and read_at_utc null, while the feed entry for the same key
    carried https://www.fotmob.com/match/5996785 read at 12:03:08Z. The document was carried, not rebuilt, and a
    carried document keeps its old block - so a citation the feed has held since the copy line landed never reached
    the screen. A head-to-head that says where its rows came from and not which page is the one question a reader
    asks of it, so the two fields are filled and nothing else about the block moves. A block with no rows, or one
    that already names its page, is left alone.
    """
    block = (doc or {}).get('h2h')
    if not isinstance(block, dict) or not block.get('matches'):
        return False
    if block.get('source_url') or not isinstance(feed_entry, dict) or not feed_entry.get('source_url'):
        return False
    block['source_url'] = feed_entry.get('source_url')
    block['read_at_utc'] = feed_entry.get('read_at_utc')
    return True


def h2h_block(h):
    """The head-to-head block the screen prints, or None when nothing was read for this fixture.

    "a row whose page was read and carried no previous meeting is a fact, and the
    screen must not go silent about it." match_h2h.json says which fixtures those are - state no_rows, with the
    page it read and when - and returning None there made a stated zero indistinguishable from a source nobody
    read. The line says what the file says, in the file's own words, and carries the page and the read time it
    rests on. A fixture with no entry at all still returns None: nothing was read for it, and `absent.h2h` says so.
    """
    if not h:
        return None
    if str(h.get('state') or '') == 'no_rows' and not (h.get('matches') or []):
        return h2h_block_stated({'matches': [], 'finished_matches': h.get('finished_matches') or 0,
                                 'state': 'no_rows', 'source': h.get('source') or S_FOTMOB_H2H,
                                 'source_key': S_H2H,
                                 'source_url': h.get('source_url'), 'read_at_utc': h.get('read_at_utc'),
                                 'unreadable_rows': h.get('unreadable_rows')})
    if h.get('state') != 'ok' or not h.get('matches'):
        return None
    # A meeting whose competition name was removed by evidence is not printed. The
    # row carries `league_ar_dropped` when the clubs proved a competition its Latin label does not name, and a
    # meeting printed without its competition is worse than a shorter list - the same rule page_h2h_block states.
    kept = [m for m in h['matches'] if not (m.get('league_ar_dropped') and not m.get('league_ar'))]
    rows, unreadable = [], 0
    for m in kept:
        if len(rows) >= 10:
            break
        # A meeting whose Arabic name the source does not give is printed with the
        # source's own Latin spelling, and the row says so. The two lanes had disagreed: build_match_h2h keeps
        # the Latin name ("an English name is better than an absent row"), while the rule here refused a Latin
        # name on an Arabic screen. The parent settled it: the rule against Latin was written for a *generated*
        # transliteration, which looks Arabic and is not; `WSG Tirol` is the source's own name. So `home_ar`
        # stays null - nothing is written as Arabic that is not - and `home_name` carries the spelling to print,
        # with `name_source` and `name_script` telling the screen it is Latin and to lay it out LTR. Only a
        # meeting with no name in either script is left out, and then the block says how many.
        home_ar, away_ar = m.get('home_ar'), m.get('away_ar')
        home_name, away_name = m.get('home_name'), m.get('away_name')
        latin = not (home_ar and away_ar)
        if latin and not ((home_ar or home_name) and (away_ar or away_name)):
            unreadable += 1
            continue
        label = competition_label(m.get('league_ar'))
        row = {'utc': m.get('utc'), 'home_ar': home_ar, 'away_ar': away_ar,
               'score_home': m.get('score_home'), 'score_away': m.get('score_away'),
               'competition_ar': label}
        if latin:
            row['home_name'] = home_ar or home_name
            row['away_name'] = away_ar or away_name
            row['name_source'] = 'source_latin'
            row['name_script'] = 'latin'
        verdict, why = h2h_label_verdict(label, m.get('home_id'), m.get('away_id'))
        if verdict == 'contradicted':
            row['competition_ar'] = None
            row['competition_ar_unverified'] = True
            row['competition_ar_rejected'] = {'value': label, 'why': why}
        if not row.get('competition_ar'):
            row['competition_ar_absent'] = 'label_rejected' if verdict == 'contradicted' else 'no_label_in_source'
        rows.append(row)
    # "any number on the screen has to match what is under it." `finished_matches`
    # is the source's count of finished meetings and `shown` is how many rows this block prints. When a meeting
    # is withheld, the number the screen reads says what is printed and the source's own count is kept beside it
    # as `finished_matches_source`, so a tab can never print a total over an empty list.
    # The fixture entry this block was built from states when its meetings were read, and the block is the only
    # thing a screen sees: without the stamp here, 483 published blocks said where their rows came from and not
    # when, which is the one question a reader asks of a head-to-head list.
    # `h2h_count` is the same number as `shown`, under the name the screen reads. Two names for one value is not a
    # second fact: `shown` was written for the block's own reader and reads like an internal flag, and a screen that
    # has to know a block is short should not have to learn that word (parent 2026-12-11 16:20: "الشاشة تقرا اسم واحد
    # مش shown/available اللي شكلها داخلي"). Nothing about the value changes.
    out = {'matches': rows, 'shown': len(rows), 'h2h_count': len(rows),
           'finished_matches': h.get('finished_matches'),
           # The block says the page it was read from, not the file the build read that page out of. `match_h2h.json`
           # is our own cache: a reader who asks where a meeting came from is asking for the page, and the page is
           # already here in `source_url`. `source_key` keeps the old word for anything that keys on it.
           'source': h.get('source') or S_FOTMOB_H2H, 'source_key': S_H2H,
           'source_url': h.get('source_url'), 'read_at_utc': h.get('read_at_utc')}
    if unreadable:
        out['finished_matches_source'] = h.get('finished_matches')
        out['finished_matches'] = len(rows)
        out['unreadable_rows'] = unreadable
        out['unreadable_reason'] = ('%d meeting(s) name only one side in the source, so they are not printed: a '
                                    'head-to-head row with a blank side is not a fact a screen can show'
                                    % unreadable)
    if h.get('summary_published') and h.get('summary'):
        out['summary'] = h['summary']
    return h2h_block_stated(out)


def h2h_absent_reason(read_now, page_published, has_h2h, row_probed=False, has_source_id=None):
    """Why h2h has no value this cycle.

    A page-h2h file the lineup lane has not published yet is not "these two have never
    met". Zero meetings and an unread source are different facts, and neither is shown as a number: no_source says
    there is no source at all this cycle, probed_empty says the page was read and carried nothing, not_probed says
    nothing read this fixture.
    The first parameter is named for what it is, a read in this cycle, not for
    the row. The row's own fact is carried across cycles and arrives as `row_probed`; a row that says a page was
    read for it may not say `not_probed` on its h2h. This path was the largest single source of that
    contradiction - 149 of the 223 cells the landed chain carries - because it was the one reason function the
    first fix did not reach.
    """
    if has_h2h:
        return None
    if not page_published:
        return 'no_source'
    if read_now:
        return 'probed_empty'
    # A fixture with no FotMob id has no page to read, so `not_probed` and `not_read_this_cycle` were both wrong
    # words for it: they describe a queue that skipped a readable page. Measured on the served index on 2026-12-11:
    # 133 of the 139 h2h cells labelled `not_read`/`not_probed`/`not_read_this_cycle` belong to a fixture with no id
    # at all (only 312 of 1,063 rows carry one), and the id resolver's 10-day window against the backfill's 400 days
    # is why they never get one. `no_source_id` says what is true - there is no address, not a missed read - and it
    # is the same word the stats lane uses for the same fact (parent 2026-12-11 16:52: "عيب تسمية").
    if has_source_id is False:
        return 'no_source_id'
    return 'not_read_this_cycle' if row_probed else 'not_probed'


def page_h2h_block(lu):
    """Head-to-head carried by the lineup file's own FotMob read, mapped to Arabic by team id.

    The block is written only for rows where BOTH sides have an Arabic name in crests_by_id.json and
    the competition has an Arabic name in build_match_h2h_ar.MAP: a Latin name on an Arabic screen, or
    a meeting printed without its competition, is worse than a shorter list.
    """
    raw = (lu or {}).get('h2h') or {}
    rows = raw.get('last5') or []
    if not rows:
        return None
    ar = {str(t.get('ys_team_id')): t.get('name_ar') for t in (load('crests_by_id.json') or {}).get('teams') or []}
    try:
        from build_match_h2h_ar import MAP as LEAGUE_AR
    except Exception:
        LEAGUE_AR = {}
    out = []
    for r in rows:
        home_ar, away_ar = ar.get(str(r.get('home_id'))), ar.get(str(r.get('away_id')))
        comp_ar = LEAGUE_AR.get(r.get('league_latin') or '')
        if not home_ar or not away_ar or not comp_ar:
            continue
        label = competition_label(comp_ar)
        row = {'utc': r.get('utc'), 'home_ar': home_ar, 'away_ar': away_ar,
               'score_home': r.get('score_home'), 'score_away': r.get('score_away'),
               'competition_ar': label}
        # The same gate the published h2h file passes through, because this route
        # reads the Latin name off a lineup file and names it from the same table.
        verdict, why = h2h_label_verdict(label, r.get('home_id'), r.get('away_id'))
        if verdict == 'contradicted':
            row['competition_ar'] = None
            row['competition_ar_unverified'] = True
            row['competition_ar_rejected'] = {'value': label, 'why': why}
            row['competition_ar_absent'] = 'label_rejected'
        out.append(row)
    if not out:
        return None
    return {'matches': out[:5], 'source': raw.get('source'),
            'source_url': raw.get('source_url'), 'read_at_utc': raw.get('read_at_utc')}


def player_identity_of(row, photo_key='player_photo'):
    """The athlete id a goal row can publish, and where it came from.

    2026-12-12 17:08 Cairo (owner): the id was already in the row - inside the photo path - and never written as a
    field. Measured on the served documents: 0 goal rows carried `player_id`, and the id sat in `player_photo`
    (`.../Athletes/100959`). It is the same id the events lane publishes as `player_id`: in `match_events.json`
    1,610 rows carry both and the two agree in 1,610 of 1,610. A row whose photo carries no `Athletes/<n>` keeps no
    id - a missing id is a fact, an invented one is a lie.
    """
    pid = row.get('player_id')
    if pid:
        return pid, row.get('player_id_source') or '365sports athleteId'
    m = re.search(r'Athletes/(\d+)', str(row.get(photo_key) or ''))
    if m:
        return m.group(1), '365sports photo path'
    # 2026-12-13 (parent): a sofascore lineup row states its player id in the same place 365 does - inside the photo
    # path (`https://api.sofascore.com/api/v1/player/2690531/image`) - and no field carried it, so two different
    # players who share an Arabic name were indistinguishable on the screen and in any join. Measured on the 1,423
    # served documents at 2026-12-13T12:11Z: 0 of 2,970 lineup rows carried `player_id`, and the one document with
    # a name on both sides (`2026-12-10|15:00|ys:139526|ys:585662`, محمود أوكا) held two different sofascore ids,
    # 2690531 and 1508227. The source is named in the field, so an id from another source is never read as 365's.
    m = re.search(r'/player/(\d+)/image', str(row.get(photo_key) or ''))
    if m:
        return m.group(1), 'sofascore player id in the photo path'
    return None, None


PLACEHOLDER_PHOTO = re.compile(
    r'(default|no_player|no-player|placeholder|silhouette|unknown|blank|avatar|generic|missing)\.(png|jpe?g|webp)$',
    re.I)
PHOTO_ABSENT_PLACEHOLDER = ('placeholder_not_a_photo: the source answers a generic image for a player it has no '
                            'photo for, so the row states no photo and the screen draws its own')


def real_photo(url):
    """The photo URL, or None when what the source sent is a placeholder.

    Owner 2026-12-13 (parent): a placeholder is not a photo. Measured on the 1,423 served documents at
    2026-12-13T13:00Z across every photo field (goals, lineups, scorers): 4,501 photo URLs, 20 of them placeholders,
    all on goal rows - `imgs.ysscores.com/player/48/default.png` (14) and `.../no_player.png` (6), the same image on
    seven and five different players. The card builds `Triple(name, photo, cancelled)`, so a placeholder is drawn as
    that player's face. The row keeps its name, states no photo, and says why; the screen draws its own fallback.
    """
    u = str(url or '').strip()
    if not u:
        return None
    return None if PLACEHOLDER_PHOTO.search(u) else u


def carry_the_goals_the_published_document_holds(doc, prev_doc):
    """Keep the goal list the published document carries when this cycle read no event for the fixture.

    Owner 2026-12-18 (parent 02:15): a row with a score and a list that do not agree, with no marker, is a counter
    that fails - and the other half of that rule is that a cycle which read nothing is not evidence that nothing
    happened. Measured on refresh-match-details run 50194326062: the row 2026-12-17|20:00 published 3 goals, this
    build produced 0 because live_ticks.json had fallen 217 -> 39 rows, and the content guard refused the push with
    3 undeclared removals. Returns the rows it carried, or None when the published document has none.
    """
    rows = (prev_doc or {}).get('goals')
    if not isinstance(rows, list) or not rows:
        return None
    doc['goals_carried'] = {
        'from': 'the published document for this fixture',
        'written_at': (prev_doc or {}).get('written_at'),
        'rows': len(rows),
        'rule': 'a cycle that read no goal event for this fixture keeps the list the published document carries; an '
                'empty read is not a match without goals'}
    return rows


def goals_block(events, scorers, match_key=None):
    out = []
    witness = goals_page_witness(match_key)
    for e in (events or []):
        if (e.get('type') or '') not in ('goal', 'penalty_goal', 'own_goal'):
            continue
        _pid, _pid_src = player_identity_of(e)
        _photo = real_photo(e.get('player_photo'))
        _row = {'minute': e.get('minute'), 'team': e.get('team'), 'player_ar': e.get('player_ar'),
                'player_script': name_script.script_of(e.get('player_ar')),
                'player_photo': _photo, 'type': e.get('type'),
                'assist_ar': e.get('assist_ar'),
                'assist_script': name_script.script_of(e.get('assist_ar')), 'state': e.get('state'),
                # 2026-12-12: the identity the photo path already held, now a field of its own
                'player_id': _pid, 'player_id_source': _pid_src,
                'source_urls': e.get('source_urls') or []}
        if e.get('player_photo') and not _photo:
            _row['player_photo_absent'] = PHOTO_ABSENT_PLACEHOLDER
        out.append(_row)
    if out:
        return out
    for side in ('home', 'away'):
        for s in ((scorers or {}).get(side) or []):
            _pid, _pid_src = player_identity_of(s, photo_key='photo')
            cited = s.get('source_urls') or ([s['source_url']] if s.get('source_url') else [])
            # A fixture-level read need not have reported this single-source goal.
            if not cited and witness and not str(s.get('state') or '').startswith(('single_source', 'single-source')):
                cited = [witness['url']]
            _photo = real_photo(s.get('photo'))
            _row = {'minute': s.get('minute'), 'team': side, 'player_ar': s.get('player'),
                    'player_script': name_script.script_of(s.get('player')),
                    'player_photo': _photo, 'type': s.get('type'), 'assist_ar': None,
                    'assist_script': None, 'state': s.get('state'),
                    'player_id': _pid, 'player_id_source': _pid_src,
                    'source_urls': cited}
            if s.get('photo') and not _photo:
                _row['player_photo_absent'] = PHOTO_ABSENT_PLACEHOLDER
            out.append(_row)
    return out or None


# ---- goals: one goal reported by two sources is one goal -------------------
# A screen that prints four scorers under a 2-0 is worse than a screen with no
# scorers. The events lane merges three feeds, and the same goal arrives from two of them (a live tick one or
# two minutes after the page goal, often with no player name), so the row list carried duplicates and 24
# finished fixtures published a goal list that contradicted their own score. Two rules here:
#   * rows that can be the same goal are one goal, and a cluster counts as the most any single source reported
#     in it - a genuine brace stays a brace, because one source never reports its own goal twice;
#   * a list that still disagrees with the score is not published, the score stands.
AR_MARKS = re.compile('[\u064B-\u0652\u0670\u0640]')
GOAL_TYPES = ('goal', 'penalty_goal', 'own_goal')


def goal_name_key(s):
    if not s:
        return None
    s = AR_MARKS.sub('', s)
    for a, b in (('\u0623', '\u0627'), ('\u0625', '\u0627'), ('\u0622', '\u0627'),
                 ('\u0649', '\u064a'), ('\u0629', '\u0647')):
        s = s.replace(a, b)
    return re.sub(r'\s+', '', s) or None


def goal_source_label(g):
    """Which feed a row came from, as the events lane records it in `state`."""
    st = (g.get('state') or '').lower()
    if 'live_ticks' in st:
        return 'ticks'
    if 'two_source' in st:
        return 'two'
    if 'ysscores' in st:
        return 'ys'
    if 'filgoal' in st:
        return 'fg'
    if '365' in st:
        return '365'
    return 'unknown'


def goal_urls(g):
    """The urls behind a goal row, whichever shape the events lane recorded them in.

    `match_events.json` writes `source_urls` as plain url strings on the older rows and as
    {"url", "read_at_utc", "source"} objects on the rows the events lane began writing at 01:39Z. `set()` over
    the second shape raises TypeError: unhashable type: 'dict', which killed every run of this builder from
    01:57Z: the index stopped being rebuilt and the whole details screen - form, h2h, players - stayed on an
    older centre. A url is a url in either shape; the stamp beside it is not this lane's to compare.
    """
    out = []
    for u in g.get('source_urls') or []:
        if isinstance(u, dict):
            u = u.get('url') or u.get('source_url') or ''
        if isinstance(u, str) and u.strip() and u not in out:
            out.append(u)
    return out


def goal_same_event(a, b):
    """Whether two rows can be the same goal: same side, minutes close, the same player or one unnamed."""
    if a.get('team') != b.get('team'):
        return False
    if set(goal_urls(a)) & set(goal_urls(b)):
        return False
    ma, mb = a.get('minute'), b.get('minute')
    if ma is None or mb is None:
        return False
    d = abs(ma - mb)
    na, nb = goal_name_key(a.get('player_ar')), goal_name_key(b.get('player_ar'))
    own = (a.get('type') == 'own_goal') != (b.get('type') == 'own_goal')
    if na and nb:
        if na == nb:
            return d <= 5
        return own and d <= 2
    return d <= 8


def goal_richest(rows):
    def weight(g):
        return (1 if g.get('player_ar') else 0,
                1 if (g.get('state') or '').startswith('two_source') else 0,
                1 if g.get('assist_ar') else 0)
    return sorted(rows, key=weight, reverse=True)[0]


def goals_merge(goals):
    """Collapse rows that report one goal. Returns (rows, number of rows that went)."""
    goals = [g for g in (goals or []) if g.get('team') in ('home', 'away')]
    if len(goals) < 2:
        return goals, 0
    clusters = []
    for g in goals:
        for cl in clusters:
            if all(goal_same_event(g, m) for m in cl):
                cl.append(g)
                break
        else:
            clusters.append([g])
    out = []
    for cl in clusters:
        per = {}
        for m in cl:
            per[goal_source_label(m)] = per.get(goal_source_label(m), 0) + 1
        best = dict(goal_richest(cl))
        urls = []
        for m in cl:
            for u in goal_urls(m):
                if u not in urls:
                    urls.append(u)
        best['source_urls'] = urls
        if len(cl) > 1:
            best['merged_from'] = len(cl)
        for _ in range(max(per.values())):
            out.append(dict(best))
    return out, len(goals) - len(out)


def goals_side_count(goals):
    """The count a score is compared against: a goal the page marks cancelled is on the screen and not in the score.

    2026-12-18 (parent 02:15): the 83' goal in 2026-12-17|20:00 is `disallowed` and stays on the row - it is a thing
    somebody saw - so counting it against a 1-1 score made a correct list look like a contradiction and dropped it.
    Only the types that put a goal on the board count.
    """
    scoring = [g for g in (goals or []) if str(g.get('type') or 'goal') in GOAL_TYPES]
    return (sum(1 for g in scoring if g.get('team') == 'home'),
            sum(1 for g in scoring if g.get('team') == 'away'))


def goals_wanted(score):
    if not score or score.get('home') is None or score.get('away') is None:
        return None
    return (score.get('home'), score.get('away'))


def goals_reconcile(goals, score):
    """Return (rows to publish, why the list is absent). A list that contradicts the score is not published."""
    want = goals_wanted(score)
    if not goals:
        return None, None
    got = goals_side_count(goals)
    if want is None or got == want:
        return goals, None
    return None, ('the goal list read for this fixture says %d-%d and the score says %d-%d, so the list is not '
                  'published and the score stands' % (got[0], got[1], want[0], want[1]))


def drop_goals_that_contradict_the_score(doc, rec=None, index_row=None):
    """A goals block that disagrees with the row's own score does not ship, and the row says why.

    2026-12-10: a shard built mid-match carries the goal list of that minute. When a later build's fresh block is
    dropped (every row unwitnessed) the old block is carried, and the shard then publishes a list that contradicts
    its own score: `2026-12-09|16:00|ys:102122|ys:102153` shipped 2-1 with one goal named and
    `2026-12-09|20:00|ys:9825|ys:8633` shipped 2-4 with four, while `absent_reason.goals` on the same file said "the
    block is not published". The list is what the screen draws, so the sentence lost to the data.

    A block that does not add up is removed here, with the two numbers named in the reason, and
    `goals_stale_dropped` records expected and found so the next build reads the fixture again instead of carrying
    the same list forward. A row with no goals, or with no score to compare against, is left alone: absence is not a
    contradiction, and a row that agrees has the marker cleared.
    """
    want = goals_wanted(doc.get('score') or (rec or {}).get('score'))
    rows = doc.get('goals')
    if want is None or not rows:
        doc.pop('goals_stale_dropped', None)
        doc.pop('score_at_validation', None)
        return doc
    got = goals_side_count(rows)
    if got == want:
        doc.pop('goals_stale_dropped', None)
        # The score this list was checked against, written beside the list it belongs to. A score that moves after
        # this write (the live lane owns it) leaves a list that can no longer be trusted against the score on the
        # screen; whoever draws the list compares the two numbers instead of guessing which one is current.
        doc['score_at_validation'] = '%d-%d' % (want[0], want[1])
        return doc
    doc.pop('goals', None)
    doc.pop('goals_witness', None)
    doc.pop('goals_merged', None)
    doc.pop('score_at_validation', None)
    said = ('the goal list on this row says %d-%d and the score says %d-%d, so the list is dropped and the score '
            'stands; the fixture is read again next build' % (got[0], got[1], want[0], want[1]))
    token = 'goals_fewer_than_score' if sum(got) < sum(want) else 'goals_more_than_score'
    doc.setdefault('absent', {})['goals'] = '%s: %s' % (token, said)
    # the index says whether a row has a goal list, and it is built before this point: a row whose list was just
    # dropped must not leave the index claiming one, or the app draws a block it was told would be full.
    if isinstance(index_row, dict) and isinstance(index_row.get('has'), dict):
        index_row['has']['goals'] = False
    # 2026-12-10 (the index said `has.goals: false` and `absent.goals: null` on the same row while the
    # document said `goals_fewer_than_score` - the token was written on the document only. A row that does not
    # serve a block states why it does not, in the same map as every other field, and that map is the index's.
    if isinstance(index_row, dict):
        index_row.setdefault('absent', {})['goals'] = token
    doc.setdefault('absent_reason', {})['goals'] = said
    doc['goals_stale_dropped'] = {'expected': {'home': want[0], 'away': want[1]},
                                  'found': {'home': got[0], 'away': got[1]},
                                  'rule': 'a goal list that disagrees with its own score is not published, and the '
                                          'next build reads the fixture again rather than carrying the list'}
    return doc


UNVERIFIED_FINAL_GOALS = 'unverified_final_goals'
UNVERIFIED_FINAL_GOALS_REASON = (
    'This finished match has no verified final score, and the goal list contains an event with no source page. '
    'The list is withheld so it cannot be counted as a final score.')


def withhold_unverified_final_goals(doc, centre_row, index_row=None):
    """Do not turn unwitnessed fallback goals (including legacy rows without state) into a result."""
    centre_row = centre_row or {}
    if (centre_row.get('status') or doc.get('status')) not in ('finished', 'ft', 'ended'):
        return False
    score = doc.get('score')
    if isinstance(score, dict) and score.get('verified_url') and goals_wanted(score) is not None:
        return False
    if centre_row.get('score_source_state') == 'sourced' and (
            goals_wanted(centre_row.get('score')) is not None or
            goals_wanted({'home': centre_row.get('score_home'), 'away': centre_row.get('score_away')}) is not None):
        return False
    goals = doc.get('goals') or []
    if not any(not block_witness([goal]) and
               (not goal.get('state') or str(goal['state']).startswith(('single_source', 'single-source')))
               for goal in goals):
        return False
    # Keep no partial list: the consumer could count its remaining events as the result.
    for name in ('goals', 'goals_witness', 'goals_basis', 'goals_merged', 'score_at_validation', 'goals_stale_dropped'):
        doc.pop(name, None)
    doc.setdefault('absent', {})['goals'] = UNVERIFIED_FINAL_GOALS
    doc.setdefault('absent_reason', {})['goals'] = UNVERIFIED_FINAL_GOALS_REASON
    if isinstance(doc.get('coverage'), dict):
        doc['coverage']['goals'] = field_coverage(doc)['goals']
    if isinstance(index_row, dict):
        index_row.setdefault('has', {})['goals'] = False
        index_row.setdefault('absent', {})['goals'] = UNVERIFIED_FINAL_GOALS
        index_row.setdefault('absent_reason', {})['goals'] = UNVERIFIED_FINAL_GOALS_REASON
        index_row.pop('goals_witness', None)
    return True


GOALS_READS_FILE = 'data/goals_page_reads.json'
_GOALS_READS = None


def goals_page_reads():
    """What each page read for a fixture said about its goals, as the reading lane recorded it.

    `scored_match_without_goal_list` covered two different facts and the screen
    showed the same thing for both - a fixture whose goals a page states and we never read, and a fixture whose
    goals no source states at all. The first is our gap and is fixable by reading; the second is the source's and
    is not. The file this reads is the record of the reads: one entry per fixture with the pages read, each page's
    url, the time it was read and how many goal events it carried. No entry means no page was read, and then this
    build keeps saying the old thing rather than inventing a coverage claim.
    """
    global _GOALS_READS
    if _GOALS_READS is None:
        doc = load(GOALS_READS_FILE) or {}
        _GOALS_READS = doc.get('matches') or {}
    return _GOALS_READS


def goals_page_witness(match_key):
    """The page that states this fixture's goals, or None.

    The goals block built from `scorers` carried `source_urls: []` on every row, and
    the witness guard further down (`:2293`) drops a block whose every row is unwitnessed - so the fallback was a value
    with no reader behind it and the block it built was thrown away. The read that states the goals is already recorded
    per fixture in `data/goals_page_reads.json`; this is where the block picks it up. No read for the fixture means the
    row keeps `[]`: absent stays absent, and is never filled from a neighbouring fixture or a guess.
    """
    row = (goals_page_reads() or {}).get(match_key) or {}
    for page in row.get('pages') or []:
        if (page.get('url') and page.get('read_at_utc')
                and isinstance(page.get('goal_events'), int) and page['goal_events'] >= 1
                and (page.get('state') or 'read') == 'read'):
            return page
    return None


_CENTRE_GOAL_COUNTS = None


def centre_goal_counts():
    """How many goals match_center.json publishes per match_key, read once per process.

    2026-12-10 (owner): this build called a goal list `goals_missing` on six rows whose centre row published the
    same fixture's goals with `two_source_agree` on every entry, so two served files answered one fact two ways.
    The reason below describes THIS build's block; it may not claim the goals do not exist while another served
    file lists them. An unreadable or absent centre is an empty map, not an error: the reason then falls back to
    what this build alone knows.
    """
    global _CENTRE_GOAL_COUNTS
    if _CENTRE_GOAL_COUNTS is None:
        counts = {}
        try:
            for r in (load('match_center.json') or {}).get('matches') or []:
                sc = r.get('scorers')
                n = sum(len(v or []) for v in sc.values()) if isinstance(sc, dict) else len(sc or [])
                if n and r.get('match_key'):
                    counts[r['match_key']] = n
        except Exception:
            counts = {}
        _CENTRE_GOAL_COUNTS = counts
    return _CENTRE_GOAL_COUNTS


def goals_absence_from_score(score, goals, match_key=None):
    """Why the goal list is absent, read from the score this build publishes.

    A reason that describes the previous build is worse than none: a fixture that has just scored still said "the
    previous build published this and no page read this cycle states it", which is a statement about our own
    history while the screen shows 1-0 with nothing behind it. The score is the fact this build holds, so the
    reason is read from it: a goalless draw has no goal list by definition, a match that has scored with no list
    is a gap on our side, and a list shorter than the score is the same gap with a partial list.
    """
    want = goals_wanted(score)
    if want is None:
        # no score published: this build cannot say anything about the goals, so the reason it already wrote stands
        return None
    scored = want[0] + want[1]
    have = len(goals or [])
    if have == 0:
        if scored == 0:
            return 'no_goals_in_a_0_0'
        pages = ((goals_page_reads().get(match_key) or {}).get('pages') or []) if match_key else []
        if pages:
            # a page that states a goal is a gap of ours: the goals exist and this build has none of them
            why = 'goals_missing' if any((p.get('goal_events') or 0) > 0 for p in pages) else 'source_does_not_cover'
        else:
            why = 'scored_match_without_goal_list'
        # The three reasons above all say this build has no list. None of them may say the goals do not exist
        # while a file this build already serves lists them. Measured 2026-12-10: six rows said goals_missing with
        # the centre carrying the same goals with two_source_agree on every entry. A list this build read and
        # dropped (goals_fewer_than_score / goals_more_than_score) keeps its own reason: that one already names the
        # list it read, and it is a statement about the list, not about whether the goals exist.
        if match_key and (centre_goal_counts().get(match_key) or 0):
            return 'goals_published_in_centre'
        return why
    if scored and have < scored:
        return 'goals_fewer_than_score'
    if scored and have > scored:
        # a list with more goals than the score is a list this build cannot publish, and until now it carried no
        # reason at all: the row said nothing while the screen showed a score with no scorers under it
        return 'goals_more_than_score'
    return None


# Reasons that are a statement about a score. Only these may be replaced when the document publishes no score:
# a reason naming a source we may not read is not a statement about a score and stands on its own.
# Owner 2026-12-13 (parent): a match that has not started has no goals.
# Measured on the 806 served documents that day: one carried a goal list under `not_started` -
# `2027-01-05|15:00|ys:178268|ys:101745`, three goals for the home side, no `source_urls` on any of them and
# `data_as_of` 2026-12-10 - which reads as another fixture's list between the same two clubs attached to the next
# meeting. A goal list on a fixture that has not kicked off is either another match's list or a status that is
# wrong, and neither is published: the goals go and the reason stays.
NOT_STARTED_STATUSES = frozenset(('not_started', 'scheduled', 'tbd'))

SCORE_DERIVED_GOALS_REASONS = frozenset((
    'no_goals_in_a_0_0', 'scored_match_without_goal_list', 'goals_missing', 'source_does_not_cover',
    'goals_published_in_centre', 'goals_fewer_than_score', 'goals_more_than_score'))


GOALS_ABSENT_SENTENCES = {
    'goals_not_checked': ('this build publishes no score for this fixture, so it cannot say why the goal list is '
                          'absent: a reason carried from an earlier build was written against a score this document '
                          'no longer states, and absence is not checked from nothing'),
    'no_goals_in_a_0_0': 'the score is 0-0, so there are no goals to list',
    'scored_match_without_goal_list': ('the score says %d-%d and no page read for this fixture states the goal '
                                       'list, so the block is absent and the gap is ours'),
    'goals_fewer_than_score': ('the score says %d-%d and the goal list read here names %d goal(s), so the block is '
                               'not published and the gap is ours'),
    'goals_more_than_score': ('the score says %d-%d and the goal list read here names %d goal(s), so the block is '
                              'not published and the gap is ours'),
    'goals_missing': ('a page read for this fixture states %d goal(s) and this build carries no goal list, so the '
                      'block is absent and the gap is ours'),
    'source_does_not_cover': ('every page read for this fixture states the score and none of them lists a goal, so '
                              'the source does not cover the goal list'),
    'not_started_has_no_goals': ('this fixture has not started, so it has no goals: a goal list on a match that has '
                                 'not kicked off is another fixture\'s list or a status that is wrong, and neither '
                                 'is published'),
    'goals_published_in_centre': ('the centre publishes %d goal(s) for this fixture and this build carries no list '
                                  'of its own, so the block is absent here and the goals are not missing'),
}


def apply_goals_absence(doc):
    """Set the goals reason from the score the row publishes, in the same write.

    Runs on the row as it is about to be published, after the built row and the stopped row have both written
    their absent map. A fixture that was 0-0 and is 1-0 by the end of the same cycle is exactly the case where a
    reason inherited from the previous build describes a match that no longer exists, and the reason has to move
    with the score in that write rather than in the next cycle.
    """
    absent = doc.get('absent')
    if not isinstance(absent, dict):
        absent = {}
        doc['absent'] = absent
    if str(doc.get('status') or '').strip().lower() in NOT_STARTED_STATUSES:
        # The row's own status is the fact, and a goal list under it is not a gap to explain: it is a list that
        # cannot belong to this fixture. Written here rather than in a pass of its own because this is the last
        # write before the row ships, and it runs on the carried rows as well as the rebuilt ones.
        if doc.get('goals'):
            doc['goals'] = []
        absent['goals'] = 'not_started_has_no_goals'
        doc.setdefault('absent_reason', {})['goals'] = GOALS_ABSENT_SENTENCES['not_started_has_no_goals']
        return 'not_started_has_no_goals'
    why = goals_absence_from_score(doc.get('score'), doc.get('goals'), doc.get('match_key'))
    if why is None and not doc.get('goals') and goals_wanted(doc.get('score')) is None:
        # Owner 2026-12-11 (parent): a reason for the goals must be written from a read equal to or newer than the
        # score in the same document. A document that publishes no score has no read to state absence from, and the
        # reason it inherited describes a match that no longer exists: `2026-12-11|11:40|ys:101919|ys:177356`
        # published `no_goals_in_a_0_0` with no score in the document at all, while the match was 1-1 and the lane
        # held both goals with names and minutes. The old reason is not restated and not deleted; it is replaced by
        # a token that says the check was not made.
        _tok = str(absent.get('goals') or '').split(':', 1)[0].strip()
        if _tok in SCORE_DERIVED_GOALS_REASONS:
            why = 'goals_not_checked'
    if not why:
        if doc.get('goals'):
            absent.pop('goals', None)
            if isinstance(doc.get('absent_reason'), dict):
                doc['absent_reason'].pop('goals', None)
        return None
    absent['goals'] = why
    want = goals_wanted(doc.get('score'))
    sentence = GOALS_ABSENT_SENTENCES.get(why)
    # `goals_not_checked` is the one reason that exists because there is no score, so it is the one reason whose
    # sentence must be written without one. Without this the inherited sentence stood while the token said the check
    # was never made - the token and the sentence disagreeing on the same document.
    if sentence and (want is not None or why == 'goals_not_checked'):
        if why == 'scored_match_without_goal_list':
            sentence = sentence % (want[0], want[1])
        elif why in ('goals_fewer_than_score', 'goals_more_than_score'):
            sentence = sentence % (want[0], want[1], len(doc.get('goals') or []))
        elif why == 'goals_missing':
            pages = ((goals_page_reads().get(doc.get('match_key')) or {}).get('pages') or [])
            sentence = sentence % max((p.get('goal_events') or 0) for p in pages)
        elif why == 'goals_published_in_centre':
            sentence = sentence % (centre_goal_counts().get(doc.get('match_key') or '') or 0)
        doc.setdefault('absent_reason', {})['goals'] = sentence
    return why


def shaped_stat_field(s):
    """One statistics field in the shape the document publishes: both readings and the pages they came from."""
    return {'key': s.get('key'), 'label_ar': s.get('label_ar'), 'home': s.get('home'),
            'away': s.get('away'), 'state': s.get('status'),
            'sources': [{'source': x.get('source'), 'url': x.get('url'),
                         'read_at_utc': x.get('read_at_utc'), 'home': x.get('home'),
                         'away': x.get('away')} for x in (s.get('sources') or [])]}


def stats_block(st):
    if not st or not st.get('stats'):
        return None
    shaped = shaped_stat_field
    rows = [shaped(s) for s in st['stats']]
    block = {'rows': rows, 'source': S_STATS, 'read_at_utc': st.get('updated_at')}
    # A field whose two readings disagree leaves `stats` and lands in `stats_conflicts` with both readings and the
    # pages they came from. This block used to stop at `stats`, so the record of the disagreement was written into
    # match_stats.json and never reached the document the screen reads: the tab showed an empty field and the file it
    # was read from said `kله تمام`. Measured on the served pair 2026-12-11: match_stats.json carried 10 conflicted
    # fields on 9 rows, and 0 of the 1,454 published documents carried `stats_conflicts` anywhere. The conflict is
    # carried now, with its rule, and the field stays out of `rows` - no side is chosen here, because a choice made
    # by the builder would be the same erasure with a nicer shape.
    conflicts = [shaped(s) for s in (st.get('stats_conflicts') or [])]
    if conflicts:
        for c in conflicts:
            c['rule'] = next((s.get('rule') for s in (st.get('stats_conflicts') or [])
                              if s.get('key') == c.get('key') and s.get('rule')), None)
            c['served'] = None
            c['why_served_nothing'] = ('the two readings disagree, so the field is published as a conflict with both '
                                       'of them and no value is drawn for it')
        block['conflicts'] = conflicts
    unverified = [shaped(s) for s in (st.get('stats_unverified') or [])]
    if unverified:
        block['unverified'] = unverified
    return block


FOTMOB_MATCH_URL = re.compile(r'fotmob\.com/match/(\d+)')


def withhold_contradicted_block(doc, mk, fotmob_map, cited_audit):
    """Withhold a stats block whose citation was rewritten from another match's page.

    A block whose citation contradicts the id the fix map proves is withheld, and
    the row records the page the numbers came from (its two teams and kickoff), the id it cited and the right id.
    The surviving evidence in a published file is `id_corrected_from`: rebuild_citations writes it on every source
    whose url it rewrote, so a row carrying it is a row whose numbers were read off a different page. This pass
    reads the finished document, which is the only place both a freshly built row and a row carried from the last
    build can be judged the same way. Nothing is deleted silently: the block moves to `stats_withheld` with both
    identities, and `absent.stats` says the citation named another match.
    """
    if doc.get('stats_withheld') and not doc.get('stats'):
        # the block was withheld earlier in this run (the row path), and a later pass wrote its own reason over
        # this one: the reason a withheld block is missing is the contradiction, and it stays that way.
        doc.setdefault('absent', {})['stats'] = 'cited_page_is_another_match'
        return 0
    st = doc.get('stats')
    if not isinstance(st, dict):
        return 0
    rows = st.get('rows') or []
    corrected = {}
    cited = set()
    for r in rows:
        for src in (r.get('sources') or []):
            m = FOTMOB_MATCH_URL.search(str(src.get('url') or ''))
            if m:
                cited.add(m.group(1))
            old = str(src.get('id_corrected_from') or '')
            if old:
                corrected.setdefault(old, []).append(r.get('key'))
    if not corrected:
        return 0
    _mp = (fotmob_map or {}).get(mk) or {}
    proven = str(_mp.get('fotmob_id') or '') if _mp.get('status') in ('verified', 'found') else ''
    if not proven and len(cited) == 1:
        proven = next(iter(cited))
    pages = []
    audit_ids = (cited_audit or {}).get(mk, {}).get('ids') or []
    for old, keys in corrected.items():
        e = next((x for x in audit_ids if str(x.get('fotmob_id')) == old), None)
        pages.append({'fotmob_id': old,
                      'page_url': (e or {}).get('page_url') or ('https://www.fotmob.com/match/%s' % old),
                      'page_home': (e or {}).get('page_home'),
                      'page_away': (e or {}).get('page_away'),
                      'page_kickoff_utc': (e or {}).get('page_kickoff_utc'),
                      'classified': (e or {}).get('status') or 'no page read for this id',
                      'row_keys': keys})
    doc['stats_withheld'] = {
        'cited_ids': sorted(corrected),
        'cited_pages': pages,
        'proven_id': proven or None,
        'proven_page': {'page_url': _mp.get('page_url'), 'page_home': _mp.get('page_home'),
                        'page_away': _mp.get('page_away'), 'page_kickoff_utc': _mp.get('page_kickoff_utc')},
        'rows_withheld': len(rows),
        'rule': 'a stats block whose citation was rewritten from another match is withheld, never relabelled: the '
                'numbers in it were read off that page'}
    doc.pop('stats', None)
    doc.setdefault('absent', {})['stats'] = 'cited_page_is_another_match'
    return len(rows)


# A function stood here that promoted `id_unverified` to
# `verified` once every fotmob citation in the block named one id. That is a comparison of urls, not a reading of the
# page: the doubt the state records is "these numbers may belong to another match", and a corrected url says nothing
# about the numbers. rebuild_citations rewrites the citation, so a pass that ran after it always found one id and
# always cleared the doubt - which is how four blocks read from another match's page came out `verified`. The state
# clears only when a page is read again and the row is written from what the page says (that is the stats lane, not
# this file). Until then the doubt stands: a row that stays `id_unverified` for good is the honest outcome, and a
# doubt that outlives its fix is cheaper than a confidence nobody earned. The `reverified_after_id_correction` field
# went with it - it recorded a correction no reader ever saw.


def rebuild_citations(block, proven_id):
    """Every fotmob citation comes from the map, never from the id that happened to be on the url.

    "Rebuild every cited id in match_details from the map rather than from the number
    that was there. Where the map has no id, the citation goes and the block says so." The map is the only
    statement about which fotmob page belongs to this fixture: it read the page and found this fixture's two teams
    and kickoff on it. A source entry citing another id was read from another match's page, so its id is rewritten
    to the proven one and the old id is kept beside it, or the entry goes when the map has nothing to prove.

    This runs after the id checks, which have to see the id the block actually cited, and it never touches a
    ysscores url: that is a different id space the fotmob map cannot speak to.
    """
    if not block:
        return block, None
    corrected = []
    dropped = 0
    for row in block.get('rows') or []:
        kept = []
        for s in row.get('sources') or []:
            m = FOTMOB_MATCH_URL.search(str(s.get('url') or ''))
            if not m:
                kept.append(s)
                continue
            old = m.group(1)
            if not proven_id:
                dropped += 1
                continue
            if old != proven_id:
                s = dict(s, url='https://www.fotmob.com/match/%s' % proven_id, id_corrected_from=old)
                corrected.append({'from': old, 'to': proven_id})
            kept.append(s)
        row['sources'] = kept
    if not corrected and not dropped:
        return block, None
    block['citations'] = {
        'rule': 'the fotmob id is the one data/fotmob_match_ids.json proves for this fixture',
        'corrected': corrected,
        'dropped': dropped,
        'reason': None if proven_id else 'the id map has no proven fotmob id for this fixture, so the page this '
                                         'block cited is not published as a source'}
    return block, block['citations']


def apply_ys_citation_reads(block, reads):
    """A ysscores citation stands only when the page it resolves to was read and carries this fixture.

    Every ysscores url in the served set was fetched and read against the fixture. A
    page whose own title names both teams and the file's score is proof that the url is this match, and the read
    is recorded beside the source entry so the citation is no longer a url that was built from an id and never
    read. A page that resolves to another match drops the entry, and the block says which url went and why.
    """
    if not block:
        return block, None
    proven = 0
    dropped = []
    for row in block.get('rows') or []:
        kept = []
        for s in row.get('sources') or []:
            u = str(s.get('url') or '')
            if 'ysscores.com' not in u:
                kept.append(s)
                continue
            rec = (reads or {}).get(u) or {}
            if rec.get('result') == 'proven':
                s = dict(s, read_verified={'read_at_utc': rec.get('read_at_utc'),
                                           'test': rec.get('test') or 'the page names both teams and the score',
                                           'page_title': rec.get('title')})
                proven += 1
                kept.append(s)
            elif rec.get('result') == 'failed':
                dropped.append({'url': u, 'why': rec.get('why')})
            else:
                kept.append(s)
        row['sources'] = kept
    if not proven and not dropped:
        return block, None
    block['ys_citations_proven'] = proven
    if dropped:
        block['ys_citations_dropped'] = dropped
    return block, {'proven': proven, 'dropped': dropped}


def commentators_block(rec):
    """The commentator the centre states for this fixture, and the state that says what kind of answer it is.

    The details feed published no commentator at all - the channel lane owns that half of the row, so this builder
    left it out - and 271 fixtures whose centre row carries a name reached the screen with an empty cell. The name
    is read from the centre row and published with the state the centre derived it from, because the two absences
    are not one absence: `not_announced_yet` is the source answering "later", `not_listed` is a list that was read
    and named nobody, and a card that draws both as a blank cell states neither. A name carrying `disputed` keeps
    the name it carries and brings both readings with it, because neither is chosen and neither is dropped.

    Nothing is invented and no state is inherited: a row with neither a name nor a state publishes no block, and
    the sources entry names the page the value was read from, or says the centre does not record it.
    """
    name = str(rec.get('commentator_ar') or '').strip()
    state = str(rec.get('commentator_state') or '').strip()
    if not name and not state:
        return None
    prov = rec.get('commentator_provenance') or {}
    evidence = rec.get('commentator_page_evidence') or {}
    source = pv(str(prov.get('source_label') or prov.get('source') or S_CENTRE),
                evidence.get('source_url') or prov.get('source_url'),
                evidence.get('read_at_utc') or rec.get('commentator_read_at_utc'))
    block = {}
    if name:
        block['name_ar'] = name
        block['name_ar_source'] = 'source'
        block['provenance'] = {'name_ar': dict(source)}
    if state:
        block['state'] = state
    block['sources'] = [dict(source)]
    dispute = rec.get('commentator_dispute')
    if isinstance(dispute, dict) and dispute.get('values'):
        block['dispute'] = {'rule': dispute.get('rule'), 'values': dispute.get('values')}
    return block


def broadcasts_block(entry, stamp=None):
    """Every broadcast this match carries, one element per satellite line, or (None, why there is none).

    Owner 2026-12-11 (parent): the match document is the one file a screen should have to read. Until now the
    document carried `channel` - one channel, no tuning numbers - while every channel and every satellite line lived
    in match_satellite_verified.json, so a screen that read the document could not show a frequency and a screen that
    read the other file did not know which match was on. `channel` stays beside this for the screens that already
    read it.

    A channel carried on two satellites is two elements, because a receiver takes one line at a time and an app that
    prints `firstOrNull()` prints half the answer. A line only one source states is marked `single_witness` and is
    meant to be shown as such: one page is a claim, not a confirmation.
    """
    if not isinstance(entry, dict):
        return None, ('no_channel_for_this_fixture: match_satellite_verified.json carries no row for this fixture, '
                      'so no broadcast is published here')
    rows = entry.get('broadcasts') or []
    out = []
    for b in rows:
        if not isinstance(b, dict):
            continue
        name = b.get('channel')
        if not name:
            continue
        srcs = b.get('satellite_sources')
        if not isinstance(srcs, list):
            srcs = [b['frequency_source']] if b.get('frequency_source') else []
        n = b.get('satellite_source_count')
        if not isinstance(n, int) or isinstance(n, bool):
            n = len(srcs)
        mhz = b.get('frequency_tune_mhz')
        if not isinstance(mhz, int) or isinstance(mhz, bool):
            mhz = b.get('frequency_mhz')
        el = {'channel': {'name_ar': name},
              'access': b.get('access'),
              'satellite': b.get('satellite'),
              'position': b.get('position'),
              'frequency_mhz': mhz,
              'polarity': b.get('polarity'),
              'symbol_rate': b.get('symbol_rate'),
              'fec': b.get('fec'),
              'system': b.get('system'),
              'commentator_ar': b.get('commentator_ar'),
              'frequency_source': b.get('frequency_source'),
              'read_at_utc': stamp,
              'witness': {'sources': srcs, 'count': n, 'single_witness': n <= 1}}
        # the registry's centre frequency carries a decimal on nine channels; the tune value is what a receiver
        # takes, and both are published so nothing is rounded away silently
        if b.get('frequency_centre_mhz') is not None and b.get('frequency_centre_mhz') != mhz:
            el['frequency_centre_mhz'] = b.get('frequency_centre_mhz')
        out.append(el)
    if not out:
        return None, ('no_channel_for_this_fixture: match_satellite_verified.json carries a row for this fixture and '
                      'no broadcast in it')
    return out, None


# Owner 2026-12-15 (parent): the card carries the satellite and the frequency beside the channel name, and the
# name is the only thing the match data states - no source reads a transponder. The line comes from the registry
# (`channels_frequencies.json`) and from nothing else, asked with the one key a name folds to, so a name the
# registry does not carry is null rather than the nearest spelling. A value taken from the row's own second
# spelling (`channel_alt`) publishes `via: alt`, because that name was printed on the row and a reader has to be
# able to see which of the two names produced the number.
FREQ_FILE = 'channels_frequencies.json'
_REGISTRY = None


def registry_index():
    """(name key -> channel_id, channel_id -> row) from the registry, read once per process."""
    global _REGISTRY
    if _REGISTRY is None:
        try:
            with open(os.path.join(ROOT, FREQ_FILE), encoding='utf-8') as f:
                doc = json.load(f)
            rows = doc.get('channels') or []
            by_key, _conflicts = nk.index(rows)
            _REGISTRY = (by_key, {c.get('channel_id'): c for c in rows})
        except Exception:
            _REGISTRY = ({}, {})
    return _REGISTRY


def one_line(sats):
    """The one line to publish: the marked primary, else the only line in the row. Never a pick among many.

    Owner 2026-12-15 (parent): a row with two lines and no primary marked is null - an app that tunes to the
    wrong transponder is worse than an app that shows no frequency at all.
    """
    marked = [s for s in sats if s.get('primary_line') is True]
    if len(marked) == 1:
        return marked[0], 'primary_line'
    if not marked and len(sats) == 1:
        return sats[0], 'only_line'
    return None, None


def line_names_its_source(line):
    """The source a transponder was read from, or '' when the line names none.

    parent instructed, 2026-12-17: a row publishes a tuning value only when the line says where it was read from.
    A frequency with no source is a number nobody can check, and it looks exactly like a number that was checked.
    The registry states it in three fields - `freq_source` for how the line was found, `source_url` for where, and
    `sources` for the sentence the reader can follow - and a line with none of them has nothing to publish.
    """
    for field in ('freq_source', 'source_url'):
        value = str((line or {}).get(field) or '').strip()
        if value:
            return value
    for cited in (line or {}).get('sources') or []:
        if str(cited or '').strip():
            return str(cited).strip()
    return ''


def tuning_from_the_registry(name, registry=None):
    """(line, why): {satellite, position, frequency, polarity, via, line_source} or None, and the reason.

    The name is asked of the registry with `channel_name_key`'s own key, and a name that folds to no key is null:
    no near spelling, no nearest name. An app channel (a registry row with no satellite line) and a name the
    registry does not carry both come back None; `why` says which, so a null is a measurement and not a silence.

    `channel_alt` is NOT asked. Measured 2026-12-15 on the centre's 390 rows that carry a channel: the field is a
    second station carrying the same fixture (the row states «شاهد» with `channel_alt` «MBC ACTION», «Diema Sport 3»
    or «Eleven Sports 2», and «بي إن سبورت 3» with «تايم سبورت»), so a frequency taken from it would print another
    broadcaster's transponder on this card. The one row where the two names are the same channel - «قنوات الكأس» /
    «Al Kass One» - is a registry alias that belongs in the registry, not a fallback here.
    """
    by_key, by_id = registry if registry is not None else registry_index()
    text = str(name or '').strip()
    if not text:
        return None, 'no_channel_named'
    cid = by_key.get(nk.key(text))
    if not cid:
        return None, 'no_key_in_the_registry'
    row = by_id.get(cid) or {}
    sats = row.get('satellites') or []
    if not sats:
        return None, 'in_the_registry_with_no_line'
    line, line_source = one_line(sats)
    if not line:
        return None, 'more_than_one_line_and_no_primary'
    freq = line.get('frequency')
    if freq is None:
        freq = line.get('frequency_mhz')
    if freq is None:
        return None, 'the_line_carries_no_frequency'
    named = line_names_its_source(line)
    if not named:
        # parent instructed, 2026-12-17: a transponder nobody sourced is not published. The satellite and the
        # position stay - they say which channel this is - and the numbers a receiver would tune to are null,
        # because a frequency with no source reads on a card exactly like one that was checked.
        return ({'satellite': line.get('satellite'),
                 'position': line.get('position'),
                 'frequency': None,
                 'polarity': None,
                 'via': 'name',
                 'line_source': line_source,
                 'source': None}, 'the_line_names_no_source')
    return ({'satellite': line.get('satellite'),
             'position': line.get('position'),
             'frequency': freq,
             'polarity': line.get('polarity'),
             'via': 'name',
             'line_source': line_source,
             'source': named}, 'ok')


def channel_block(rec, centre_updated_at=None):
    """The broadcaster the centre states for this fixture, in the same shape as the commentator beside it.

    The details document carried the commentator and not the channel, so a card built from it had the name of the
    man talking and no name of the station carrying him - and the centre states both on the same row, from the same
    read. A second channel the centre also states is published beside the first rather than instead of it, and a
    fixture two lists disagree on keeps both readings with the reason it carries two, because neither is chosen.

    Nothing is invented and no state is inherited: a row that states no channel, no second channel and no state
    publishes no block, and `detail_source` names the file the value was read from, that file's own build time and
    the read time the value carries when it carries one.
    """
    name = str(rec.get('channel_ar') or rec.get('channel_primary') or '').strip()
    alt = str(rec.get('channel_alt') or '').strip()
    others = [str(c).strip() for c in (rec.get('channel_others') or []) if str(c).strip()]
    state = str(rec.get('channel_state') or '').strip()
    dispute = rec.get('channel_disputed')
    disputed = [dict(d) for d in dispute if isinstance(d, dict) and d.get('channel')] \
        if isinstance(dispute, list) else []
    if not (name or alt or others or state or disputed):
        return None
    prov = rec.get('channel_provenance') or {}
    read = rec.get('channel_read_at_utc')
    source = pv(str(prov.get('source_label') or prov.get('source') or S_CENTRE),
                prov.get('source_url'), read)
    block = {}
    if name:
        block['name_ar'] = name
        block['name_ar_source'] = 'source'
    if alt:
        block['alt_ar'] = alt
    if others:
        block['others_ar'] = others
    if state:
        block['state'] = state
    note = str(rec.get('channel_state_note_ar') or '').strip()
    if note:
        block['state_note_ar'] = note
    if disputed:
        block['dispute'] = {
            'rule': 'a second list states another channel for this fixture; both readings are kept and neither is chosen',
            'values': disputed}
    tuning, tuning_why = tuning_from_the_registry(name)
    block['tuning'] = tuning
    if tuning is None:
        block['tuning_absent'] = tuning_why
    block['sources'] = [dict(source)]
    block['detail_source'] = {'file': 'match_center.json',
                              'file_updated_at': centre_updated_at,
                              'value_read_at_utc': read}
    return block


# A competition's own table sometimes spells a club with a word the shared key must not fold away. «منتخب» in
# front of a club is how one Egyptian table prints السويس بتروجيت, while the same word elsewhere means a national
# side - removing it as a fold would make «منتخب مصر» and «مصر» one club, which is two different teams. So the pair
# is written here as a name the source printed, scoped to the competition it was read in, and it is not a rule that
# reaches any other competition or any other word.
SCOPED_CLUB_ALIASES = {
    'الدوري المصري': {'منتخب السويس بتروجيت': 'السويس بتروجيت'},
}


def scoped_club_alias(name, competition):
    """The name this competition's table prints for a club, or None when the pair is not written down."""
    table = SCOPED_CLUB_ALIASES.get(str(competition or '').strip()) or {}
    return table.get(str(name or '').strip())


def competition_entry(doc, name):
    """The competition's entry in a published file, found by the value the file carries and not only by its key.

    A competition is keyed by whatever the source called it when the file was built - `دوري ORA` for the Egyptian
    league, with `display_ar` saying `الدوري المصري` and `keys` listing both - so a lookup on the key alone
    reported a table that was there as a table that does not exist, and the counter could not tell "the source
    publishes none" from "it is here under another name". Every field the file states as a name for the
    competition is tried, and only an exact string counts: a near match here would put another league's table on
    this fixture, which is the defect this lookup exists to avoid.
    """
    comps = (doc or {}).get('competitions')
    if comps is None:
        # A caller handed the competitions map instead of the file that holds it. That used to answer "no
        # table" for every row it was asked about - a plausible word instead of an exception - and on
        # 2026-12-11 it cost two people time in one morning. A wrong argument is a defect, not a state.
        looks_like_the_map = (isinstance(doc, dict) and bool(doc)
                              and all(isinstance(v, dict) for v in doc.values())
                              and any('tables' in v or 'status' in v for v in doc.values() if isinstance(v, dict)))
        if looks_like_the_map:
            raise ValueError('competition_entry wants the published document (the one with "competitions" '
                             'in it), not the map inside it; got %d entries keyed %s'
                             % (len(doc), sorted(doc)[:4]))
        return None
    comps = comps or {}
    name = str(name or '').strip()
    if not name:
        return None
    entry = comps.get(name)
    if isinstance(entry, dict):
        return entry
    for _key, _entry in comps.items():
        if not isinstance(_entry, dict):
            continue
        for _field in ('display_ar', 'his_list_name'):
            if str(_entry.get(_field) or '').strip() == name:
                return _entry
        for _field in ('keys', 'aliases'):
            _vals = _entry.get(_field) or []
            if isinstance(_vals, list) and name in [str(v).strip() for v in _vals]:
                return _entry
    return None


def standings_sides(rec, standings_doc, ties, name_competitions=None):
    """Where each side of this fixture sits in its competition's table, or the reason it cannot be said.

    The table is published whole because the screen shades the two rows in it, and the two rows are named here
    rather than left to the reader to find by eye. A row is tied to a side by the source's own competitor id when
    the crosswalk carries one, and only otherwise by the club's name - a name that the shared key calls the same
    club for exactly one row of this competition. Two rows or none is not a tie: the block is not published and
    the document records which of the two it was, because a guessed row puts another club's position on this
    fixture's screen and that is worse than a blank.

    `cross_competition` marks a name this competition's table and another one both carry, so the pairs can be
    reviewed by name later; it does not change the match, which is decided inside the fixture's own competition.
    """
    competition = str(rec.get('competition_ar') or '').strip()
    comp = competition_entry(standings_doc, competition)
    if not isinstance(comp, dict):
        # no entry states this competition under any of its names: a table is expected and missing, which is a
        # gap to close
        return None, 'no_standings_table_for_competition'
    rows = [r for t in (comp.get('tables') or []) if isinstance(t, dict)
            for r in (t.get('rows') or []) if isinstance(r, dict)]
    if not rows:
        # the file's own status separates "a cup, the source publishes no table for it" from "the page could not
        # be reached" and from "a league the source states and does not tabulate". One word for all three made
        # the gap look larger than it is and left nobody able to tell which of them to go and fix.
        status = str(comp.get('status') or '').strip()
        if status == 'no_table_in_source':
            return None, 'not_applicable:no_table_in_source'
        if status == 'unreachable':
            return None, 'source_unreachable'
        return None, 'no_standings_table_for_competition'
    by_competitor = {}
    for r in rows:
        cid = str(r.get('source_competitor_id') or '')
        if cid and cid in (ties or {}):
            by_competitor[str((ties or {})[cid])] = r
    sides = {}
    for side in ('home', 'away'):
        name = rec.get('%s_ar' % side)
        row = by_competitor.get(str(rec.get('%s_team_id' % side) or ''))
        matched_by = 'id'
        if row is None:
            # a repeated name is settled by the competition the fixture is in, not by the name: the table of this
            # competition is the only one consulted, and a row the key calls the same club or the same club plus a
            # qualifier is the candidate. Two candidates inside one competition is still not a tie.
            same = [r for r in rows
                    if club_name_key.compare(name,
                                             scoped_club_alias(r.get('name_ar'), competition)
                                             or r.get('name_ar')) in (club_name_key.SAME,
                                                                      club_name_key.AMBIGUOUS)]
            if len(same) > 1:
                return None, 'name_matches_more_than_one_row'
            if not same:
                return None, 'team_not_in_the_table'
            row = same[0]
            row_name = scoped_club_alias(row.get('name_ar'), competition) or row.get('name_ar')
            verdict = club_name_key.compare(name, row_name)
            if scoped_club_alias(row.get('name_ar'), competition):
                matched_by = 'name_scoped_alias'
            elif verdict == club_name_key.SAME:
                matched_by = 'name'
            else:
                matched_by = 'name_within_competition'
        sides[side] = {'rank': row.get('rank'),
                       'team_ar': row.get('name_ar'),
                       'played': row.get('played'),
                       'won': row.get('won'),
                       'drawn': row.get('drawn'),
                       'lost': row.get('lost'),
                       'goals_for': row.get('goals_for'),
                       'goals_against': row.get('goals_against'),
                       'points': row.get('points'),
                       'read_at_utc': row.get('read_at'),
                       'matched_by': matched_by,
                       'matched_names': {'fixture': name, 'table': row.get('name_ar')},
                       'cross_competition': bool(
                           name_competitions
                           and (name_competitions.get(club_name_key.key(name)) or set()) - {competition})}
    read_times = {s['read_at_utc'] for s in sides.values()}
    block = {
        'competition_ar': competition,
        'table': [{'rank': r.get('rank'), 'team_ar': r.get('name_ar'),
                   'played': r.get('played'), 'won': r.get('won'), 'drawn': r.get('drawn'),
                   'lost': r.get('lost'), 'goals_for': r.get('goals_for'),
                   'goals_against': r.get('goals_against'), 'points': r.get('points')} for r in rows],
        'sides': sides,
        # a league table is the table as it stands, not the table as it stood when the fixture was played: the
        # stamp is the read the rows came from, and the rule is on the block so a screen cannot present it as the
        # standings on the day of the match
        'as_of': comp.get('fetched_at'),
        'current_table': True,
        'as_of_rule': ('the competition table as it stands at this stamp, not as it stood when the fixture was '
                       'played'),
        'detail_source': {'file': 'competition_standings.json',
                          'file_updated_at': (standings_doc or {}).get('updated_at'),
                          'value_read_at_utc': read_times.pop() if len(read_times) == 1 else None},
    }
    return block, None


def table_full_from_standings(block, why):
    """The club's own league totals for each side, computed from our standings file, or the reason it cannot say.

    The block is the shape the screen already reads - position, points, played, wins, draws, losses, the goals and
    the difference - and every number is a field the standings row states. It used to be carried out of
    `match_stats.json`, whose only copy of it was a FotMob team-page read on 2026-12-04T22:43 whose `source_url`
    the publish guard has since replaced with `not_permitted_source`: a number from a source this repo refuses to
    publish is worse than no number, and the `form` block already says so in those words. `derived: true` and no
    `read_at_utc` say the build worked it out of the table; the block's `as_of` says which table.

    A side whose club block is missing is not this function's business: the caller writes `no_team_block` for it,
    the same reason the carried blocks already use.
    """
    if not block:
        reason = why or 'no_standings_for_competition'
        if reason in ('no_standings_table_for_competition', 'not_applicable:no_table_in_source'):
            reason = 'no_standings_for_competition'
        return {}, reason
    out = {}
    for side, s in (block.get('sides') or {}).items():
        if not isinstance(s, dict):
            continue
        played, won, drawn = s.get('played'), s.get('won'), s.get('drawn')
        lost, gf, ga = s.get('lost'), s.get('goals_for'), s.get('goals_against')
        out[side] = {'position': s.get('rank'),
                     'points': s.get('points'),
                     'played': played,
                     'wins': won,
                     'draws': drawn,
                     'losses': lost,
                     'goals_for': gf,
                     'goals_against': ga,
                     'goal_difference': (gf - ga) if isinstance(gf, int) and isinstance(ga, int) else None,
                     'competition': block.get('competition_ar'),
                     'source': 'competition_standings',
                     'as_of': block.get('as_of'),
                     'current_table': True,
                     'derived': True}
    return out, None


def scorers_from_competition(rec, scorers_doc):
    """The competition's scorer and assist lists, with this fixture's two clubs marked inside them.

    The block is NOT "the club's top scorer": it is the competition's list, and the club's own players are marked
    inside it. The old block named one player and called him the club's scorer, which is a different claim and a
    false one when the club's best man is ninth in the league. Each side's block carries the competition's top
    three, the rank this side's best player holds in the list, and how many of this side's players are in it; the
    block says in words which list it is.

    `competition_scorers.json` is our own file, read from the 365scores tables, so the block is `derived: true`
    with `as_of` and no `read_at_utc`: the read time belongs to the list, not to a computation on it. A side with
    no player in the twenty-row list is `player_not_in_scorers` and publishes no block at all - an empty column is
    worse than a named absence.
    """
    competition = str(rec.get('competition_ar') or '').strip()
    entry = competition_entry(scorers_doc, competition)
    if not isinstance(entry, dict):
        return {}, {'top_scorer': 'no_scorers_for_competition',
                    'assists_leader': 'no_scorers_for_competition'}
    out, why = {}, {}
    for key, field in (('top_scorer', 'scorers'), ('assists_leader', 'assists')):
        rows = [r for r in (entry.get(field) or []) if isinstance(r, dict)]
        if not rows:
            why[key] = 'no_scorers_for_competition'
            continue
        reads = sorted(str(r.get('read_at')) for r in rows if r.get('read_at'))
        as_of = reads[-1] if reads else None
        sides = {}
        for side in ('home', 'away'):
            name = rec.get('%s_ar' % side)
            mine = [r for r in rows
                    if club_name_key.compare(name, r.get('team_ar') or '') in (club_name_key.SAME,
                                                                              club_name_key.AMBIGUOUS)]
            if not mine:
                why[key + '_' + side] = 'player_not_in_scorers'
                continue
            best = min(mine, key=lambda r: (r.get('rank') is None, r.get('rank')))
            sides[side] = {
                'kind': 'competition_top',
                'player': best.get('player_ar') or best.get('player_en'),
                'player_latin': best.get('player_en'),
                'rank': best.get('rank'),
                'value': best.get('value'),
                'club_players_in_the_list': len(mine),
                'top': [{'rank': r.get('rank'), 'player_ar': r.get('player_ar'), 'player_en': r.get('player_en'),
                         'team_ar': r.get('team_ar'), 'value': r.get('value')} for r in rows[:3]],
                'list_scope': ('the competition list, not the club scorer: the three rows above are the '
                               'competition top three and this side players are marked inside it'),
                'source': 'competition_scorers',
                'as_of': as_of,
                'derived': True,
            }
        if sides:
            out[key] = sides
    return out, why


def events_block(rec, events_doc):
    """The goals, cards and substitutions the events file carries for this fixture, in the order they happened.

    The events lane publishes a row per fixture and this document published none of it, so a card that has the
    lineups and the channels still could not say what happened in the match. The row is tied to the fixture by its
    own match_key - the same key, not a name - and each event keeps the minute, the side, the man and the state the
    file states, so an event one source carries is not printed as if two had confirmed it.

    A fixture the file does not carry publishes no block and records why; an empty list is a fact the file states
    and is published as one.
    """
    key = str(rec.get('match_key') or '')
    rows = (events_doc or {}).get('matches') or []
    row = None
    for r in rows:
        if not isinstance(r, dict):
            continue
        if str(r.get('match_key') or '') == key or key in (r.get('legacy_keys') or []):
            row = r
            break
    if row is None:
        # 2026-12-14 (parent 13:58 Cairo): the sentence said «no events row», which reads as «this match has no
        # events» while the document may carry four goals from the live lane. It names the file it is about and
        # the read behind it, so a screen that prints it says which fact is missing.
        return None, ('no_match_events_row_for_this_fixture: match_events.json carries no row for this fixture '
                      '(%d row(s) in the file, updated_at %s)'
                      % (len(rows), (events_doc or {}).get('updated_at') or 'not stated'))
    events = [e for e in (row.get('events') or []) if isinstance(e, dict)]
    block = {
        'events': [{'type': e.get('type'), 'minute': e.get('minute'), 'side': e.get('team'),
                    'player_ar': e.get('player_ar'), 'assist_ar': e.get('assist_ar'),
                    'state': e.get('state')} for e in events],
        'detail_source': {'file': 'match_events.json',
                          'file_updated_at': (events_doc or {}).get('updated_at'),
                          'value_read_at_utc': row.get('read_at_utc')},
    }
    if row.get('ft_scorers'):
        block['full_time_scorers'] = [{'side': s.get('team'), 'player_ar': s.get('player_ar'),
                                       'minutes': s.get('minutes')}
                                      for s in row['ft_scorers'] if isinstance(s, dict)]
    return block, None


def scorers_sides(rec, scorers):
    """The scorers table's rows for this fixture's two sides, and where each man stands in it.

    The table a competition publishes is the league's twenty, so a fixture whose two clubs sit outside those
    twenty has no scorers at all - and the screen showed the league's list above a match it does not describe,
    which reads as "these are the men in this match". The rows are grouped per side here, with the rank and the
    goals each man carries, and a side with no row says so instead of vanishing.

    A side is tied to its rows by the club's name through the shared key, and only when the key calls the two the
    same club. A row the key calls ambiguous is not a tie: the whole block is withheld and the document records
    which failure it was, because a striker's goals put under the wrong badge is worse than an empty card.
    """
    competition = str(rec.get('competition_ar') or '').strip()
    comp = competition_entry(scorers, competition)
    if not isinstance(comp, dict):
        return None, 'no_scorers_table_for_competition'
    rows = [r for r in (comp.get('scorers') or []) if isinstance(r, dict)]
    if not rows:
        return None, 'no_scorers_table_for_competition'
    sides = {}
    for side in ('home', 'away'):
        name = rec.get('%s_ar' % side)
        # a repeated name is settled inside this competition: the top-scorers table belongs to one competition, so
        # a row the key calls the same club or the same club plus a qualifier is this side's row, and two of them
        # is still not a tie
        same = [r for r in rows
                if club_name_key.compare(name,
                                         scoped_club_alias(r.get('team_ar'), competition)
                                         or r.get('team_ar')) in (club_name_key.SAME,
                                                                  club_name_key.AMBIGUOUS)]
        if len({str(r.get('team_ar') or '').strip() for r in same}) > 1:
            # two clubs' rows answer to this name inside one competition: the qualifier the key could not
            # settle is the difference between them, so the block is withheld rather than merged
            return None, 'team_name_is_ambiguous'
        sides[side] = {'team_ar': name,
                       'matched_by': ('name' if all(
                           club_name_key.compare(name, r.get('team_ar')) == club_name_key.SAME for r in same)
                           else 'name_within_competition'),
                       'players': [{'rank': r.get('rank'),
                                    'player_ar': r.get('player_ar'),
                                    'goals': r.get('value'),
                                    'read_at_utc': r.get('read_at')} for r in same]}
    if not any(sides[s]['players'] for s in sides):
        return None, 'neither_side_has_a_row_in_the_top_scorers'
    read_times = {r.get('read_at') for r in rows if r.get('read_at')}
    return {
        'competition_ar': competition,
        'table_size': len(rows),
        'table': [{'rank': r.get('rank'), 'player_ar': r.get('player_ar'),
                   'team_ar': r.get('team_ar'), 'goals': r.get('value')} for r in rows],
        'sides': sides,
        'detail_source': {'file': 'competition_scorers.json',
                          'file_updated_at': (scorers or {}).get('updated_at'),
                          'value_read_at_utc': read_times.pop() if len(read_times) == 1 else None},
    }, None


def form_absent_reason(home_id, away_id, team_blocks):
    """Why a fixture has no form, in whichever of the three states is true.

    `no_source` carried three different situations - the centre records no FotMob
    team id for either side, the id has no team page fetched, and the page was read and carries no form. One token
    for three states is why the real gap (12 fixtures) could not be told apart from the structural one (219
    fixtures whose teams have no id at all). Each state now says which one it is, so a reader can count them apart
    instead of reading one number that means three things.
    """
    ids = [str(t) for t in (home_id, away_id) if t]
    if not ids:
        return 'no_fotmob_team_id'
    blocks = [team_blocks.get(t) for t in ids]
    if not any(isinstance(b, dict) for b in blocks):
        return 'no_team_page'
    return 'team_page_without_form'


def side_team_block(rec, side, team_blocks):
    """The team block for one side, and which of the row's two identities it was found under.

    The centre records two ids for a club: the FotMob id it proved, and the team id the fixture itself carries.
    The form loop read the first and nothing else, so a side whose FotMob id the centre does not record was
    published with no form even when its team block sat in the tree under the other id - 2026-12-10, AZ x Sturm
    Graz: `away_fotmob_id` null, `away_team_id` 10014, `team_blocks/10014.json` present with five rows, and the
    published row blank on that side. The second id is used when the first says nothing, and the row records which
    one it used instead of choosing in silence.
    """
    for field in ('%s_fotmob_id' % side, '%s_team_id' % side):
        tid = rec.get(field)
        if not tid:
            continue
        tb = team_blocks.get(str(tid))
        if isinstance(tb, dict) and tb:
            return tb, field, str(tid)
    return None, None, None


FORM_ASKED = 5


def team_form_key(rec, side):
    """The identity a result is filed under for one side of a centre row.

    The team id when the centre records one, the Arabic name otherwise: the centre carries `home_team_id` on some
    rows and not on others, and the name is on every row. Two spellings of one club are one key, because `norm`
    collapses the spacing and the diacritics the same way it does for every other name comparison in this file.
    """
    tid = rec.get('%s_team_id' % side)
    if tid not in (None, ''):
        return 'id:%s' % str(tid)
    return 'name:%s' % norm(rec.get('%s_ar' % side))


def form_centre_material(rows):
    """Every finished result in the centre, filed by team, plus every team the centre names at all.

    Built once per build from the rows the build already holds, so the five a team played before a fixture is a
    lookup. A row without a kickoff or without a numeric score is not a result and is not filed: a match nobody
    has played has no outcome to count.
    """
    index, seen = {}, set()
    for rec in rows or ():
        for side in ('home', 'away'):
            seen.add(team_form_key(rec, side))
        if str(rec.get('status') or '') != 'finished':
            continue
        sc = rec.get('score') or {}
        h, a = sc.get('home'), sc.get('away')
        if isinstance(h, bool) or isinstance(a, bool) or not isinstance(h, (int, float)) \
                or not isinstance(a, (int, float)):
            continue
        ko = str(rec.get('kickoff_utc') or '')
        if not ko:
            continue
        for side in ('home', 'away'):
            index.setdefault(team_form_key(rec, side), []).append((ko, rec, side))
    for key in index:
        index[key].sort(key=lambda x: x[0])
    return index, seen


TEAM_RESULTS_FILE = 'data/team_results_365.json'


def load_team_results(path=None):
    """The past results the centre does not hold, as scripts/build_team_results_365.py writes them.

    Returns (index, meta). `index` maps a folded club name to its finished matches, each one already shaped like a
    form row but marked with the archive as its source. `meta` keeps the file's own read time and whether it is
    partial, so a block built on it can say what it stands on. A missing file is not an error: the feed then
    computes form from the centre alone, which is what it did before this file existed.
    """
    path = path or os.path.join(ROOT, TEAM_RESULTS_FILE)
    try:
        with open(path, encoding='utf-8') as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return {}, None
    games = doc.get('games') or {}
    comp_name = {}
    for c in doc.get('competitions') or ():
        if c.get('c365_id') is not None:
            comp_name[str(c['c365_id'])] = c.get('competition_ar')
    index = {}
    for t in doc.get('teams') or ():
        name = t.get('team_ar')
        if not name:
            continue
        rows = []
        for gid in t.get('game_ids') or ():
            g = games.get(str(gid))
            if not g or g.get('status_text') != 'انتهت':
                continue
            rows.append(g)
        index.setdefault(norm(name), rows)
    # A club the archive was never asked about still has its matches in `games`: it turns up as the opponent of a club
    # that was asked about. Indexing only `teams` left those rows in the file and out of reach - on 2026-12-11 Al Ahly
    # and Petrol Asyut had 13 finished matches each inside `games` and no entry in this index, so their form block
    # fell back to the centre's three and two rows while the file held thirteen (parent: "الملف مايقولش «فاضي» لما
    # يكون «مقصود»"). The second pass indexes every club named in a finished game that carries a score, so a row the
    # archive holds is a row a caller can reach. It adds keys only: a club already indexed keeps the rows it had.
    for g in games.values():
        if not isinstance(g, dict) or g.get('status_text') != 'انتهت':
            continue
        h, a = g.get('score_home'), g.get('score_away')
        if not isinstance(h, (int, float)) or not isinstance(a, (int, float)):
            continue
        for side in ('home', 'away'):
            name = (g.get(side) or {}).get('name_ar')
            if not name:
                continue
            rows = index.setdefault(norm(name), [])
            if not any(r is g for r in rows):
                rows.append(g)
    meta = {'read_at_utc': doc.get('read_at_utc'), 'partial': bool(doc.get('partial')),
            'requests_refused': doc.get('requests_refused') or 0,
            'source': 'team_results_365', 'path': TEAM_RESULTS_FILE,
            'window': doc.get('window') or {}}
    return index, meta


YS_365_CROSSWALK = 'ys_365_crosswalk.json'


def load_ys_365_teams(path=None):
    """ys team id -> 365 competitor id, from the crosswalk this repo already keeps.

    A club is identified by its id, never by its spelling: the tree spells one club 77 ways across 38 clubs, so a
    name is exactly the key that lets the same match be counted twice inside the fix meant to count it once. The
    crosswalk pairs are evidence - each one was voted by a kickoff both systems named - and a club that is not in it
    gets no id here, which the caller records rather than guesses.
    """
    path = path or os.path.join(ROOT, YS_365_CROSSWALK)
    try:
        with open(path, encoding='utf-8') as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return {}
    out = {}
    for p in doc.get('pairs') or ():
        y, c = p.get('ys_id'), p.get('c365')
        try:
            if y and c not in (None, ''):
                out[str(y)] = int(c)
        except (TypeError, ValueError):
            continue
    return out


def form_match_identity(rec, ysmap):
    """(frozenset of the two clubs' 365 ids, UTC date) for a centre row, or None when a club has no pair.

    None is a real answer and it is never filled with a name here: the caller falls back to the name key and marks
    the row, so a match matched by spelling is counted and visible instead of silently equal to one matched by id.
    """
    date = str(rec.get('kickoff_utc') or '')[:10]
    if not date:
        return None
    ids = []
    for side in ('home', 'away'):
        y = rec.get('%s_team_id' % side)
        c = ysmap.get(str(y)) if y not in (None, '') else None
        if c is None:
            return None
        ids.append(c)
    return (frozenset(ids), date)


def archive_form_rows(rec, side, index, centre_rows, ysmap=None):
    """This side's finished matches from the archive that the centre does not already hold.

    The centre wins every argument: a match the centre holds is not taken from the archive, and when the two
    disagree about its score the centre's score is the one shown and the disagreement is returned beside the rows
    rather than smoothed away. A match with no score is not a result and is not counted.
    """
    team = rec.get('home_ar') if side == 'home' else rec.get('away_ar')
    ko = str(rec.get('kickoff_utc') or '')
    if not team or not ko:
        return [], []
    ysmap = ysmap or {}
    held_ids, held_names, held_rows = set(), set(), {}
    for _, r, _s in centre_rows:
        ident = form_match_identity(r, ysmap)
        name_key = (frozenset({norm(r.get('home_ar')), norm(r.get('away_ar'))}), str(r.get('kickoff_utc') or '')[:10])
        if ident is not None:
            held_ids.add(ident)
            held_rows[ident] = r
        else:
            held_names.add(name_key)
            held_rows[name_key] = r
    rows, conflicts = [], []
    for g in index.get(norm(team)) or ():
        gko = str(g.get('kickoff_utc') or '')
        if not gko or gko >= ko:
            continue
        h, a = g.get('score_home'), g.get('score_away')
        if not isinstance(h, (int, float)) or not isinstance(a, (int, float)):
            continue
        gids = [(g.get('home') or {}).get('id_365'), (g.get('away') or {}).get('id_365')]
        ident = (frozenset(gids), gko[:10]) if all(x is not None for x in gids) else None
        name_key = (frozenset({norm((g.get('home') or {}).get('name_ar')), norm((g.get('away') or {}).get('name_ar'))}),
                    gko[:10])
        at_home = norm((g.get('home') or {}).get('name_ar')) == norm(team)
        ours, theirs = (h, a) if at_home else (a, h)
        same = held_rows.get(ident) if ident is not None else None
        if same is None and name_key in held_names:
            conflicts.append({
                'archive_game_id': g.get('game_id_365'), 'date': gko[:10], 'reason': 'no_shared_key',
                'kept': 'archive-dropped',
                'why': 'the archive game and a centre row describe the same day and the same two clubs by name, but '
                       'one of the clubs has no ys->365 pair, so the two cannot be proved to be one match; it is not '
                       'counted in form and the pair is recorded here instead of being guessed'})
            continue
        if same is not None:
            sc = same.get('score') or {}
            if isinstance(sc.get('home'), (int, float)) and isinstance(sc.get('away'), (int, float)):
                if (int(sc.get('home')), int(sc.get('away'))) != (int(h), int(a)):
                    conflicts.append({
                        'match_key': same.get('match_key'),
                        'centre_score': '%d-%d' % (int(sc.get('home')), int(sc.get('away'))),
                        'archive_score': '%d-%d' % (int(h), int(a)),
                        'kept': 'centre', 'archive_source': 'team_results_365',
                        'why': 'the centre holds this match; its score is the one shown, and the archive\'s '
                               'different score is recorded here instead of replacing it'})
            continue
        rows.append({
            'date': gko[:10],
            'result': 'W' if ours > theirs else ('D' if ours == theirs else 'L'),
            'score': '%d-%d' % (int(h), int(a)),
            'opponent': (g.get('away') or {}).get('name_ar') if at_home else (g.get('home') or {}).get('name_ar'),
            'venue': 'home' if at_home else 'away',
            'source': 'team_results_365',
            'game_id_365': g.get('game_id_365'),
            'matched_by': 'id' if ident is not None else 'name',
            'read_at_utc': None,
        })
    return rows, conflicts


def form_from_centre(rec, side, index):
    """This team's finished results before this fixture, newest first, and how many the centre holds.

    A result on or after the fixture's own kickoff is not history, so it is not counted. `available` is the number
    of rows this returns, which is what the screen titles the block with: a team with three results behind it is
    shown as "the last three", never as five slots with two empty.
    """
    ko = str(rec.get('kickoff_utc') or '')
    if not ko:
        return [], 0
    prior = [x for x in index.get(team_form_key(rec, side), ()) if x[0] < ko]
    rows = []
    for _, r, s in reversed(prior[-FORM_ASKED:]):
        sc = r.get('score') or {}
        h, a = int(sc.get('home')), int(sc.get('away'))
        at_home = (s == 'home')
        ours, theirs = (h, a) if at_home else (a, h)
        rows.append({
            'date': str(r.get('kickoff_utc') or '')[:10],
            'result': 'W' if ours > theirs else ('D' if ours == theirs else 'L'),
            'score': '%d-%d' % (h, a),
            'opponent': r.get('away_ar') if at_home else r.get('home_ar'),
            'venue': 'home' if at_home else 'away',
            'competition': competition_label(r.get('competition_ar')),
            'match_key': r.get('match_key'),
            'source': 'match_center',
        })
    return rows, len(prior)


def set_form_side_from_centre(doc, rec, side, index, computed_at=None, archive=None, archive_meta=None,
                              ysmap=None):
    """Publish one side's last results from the centre, then from the archive for what the centre never held.

    The block this replaces was read off a FotMob team page and named that page as its source. This one is ours:
    `derived` is true, every row names the match it came from, and there is no block-level `read_at_utc` because
    nothing was read off a page - a read time here would be a claim about a page that was never opened.

    The centre comes first and wins every argument. The archive only adds matches the centre does not hold, and a
    match both carry with different scores keeps the centre's score while the difference is written into
    `conflicts` - the same rule `stats_conflicts` follows: a disagreement is recorded, never merged away.

    A side with no result behind it writes no block; the row says `insufficient_history` instead.
    """
    centre_rows, centre_available = form_from_centre(rec, side, index)
    extra, conflicts = [], []
    if archive:
        ko = str(rec.get('kickoff_utc') or '')
        prior = [x for x in index.get(team_form_key(rec, side), ()) if x[0] < ko]
        extra, conflicts = archive_form_rows(rec, side, archive, prior, ysmap)
        for r in extra:
            r['read_at_utc'] = (archive_meta or {}).get('read_at_utc')
    rows = centre_rows + extra
    rows.sort(key=lambda r: str(r.get('date') or ''), reverse=True)
    available = centre_available + len(extra)
    if not rows:
        return False
    block = {
        'last5': rows[:FORM_ASKED],
        'available': available,
        # The same number under the name the screen reads: how many results this side has behind it. `available` is
        # kept because the block's own readers and the derivation text name it; `count` is the one a card asks for.
        'count': available,
        'asked': FORM_ASKED,
        # The same rule: the block names the sources a person can check, and `source_key` keeps the literal the
        # feed has published so far for anything that keys on it. Nothing about the rows changes.
        'source': (S_CENTRE + ' + ' + S_ARCHIVE) if extra else S_CENTRE,
        'source_key': 'match_center+team_results_365' if extra else 'match_center',
        'derived': True,
        'derivation': ("computed from this feed's own match_center first - the finished matches this team played "
                       'before this fixture - and then from data/team_results_365.json for the matches the centre '
                       'does not hold; newest first, at most five; the centre keeps its own score wherever the two '
                       'disagree and the difference is listed in `conflicts`'),
        'computed_at_utc': computed_at,
    }
    if extra:
        block['archive'] = {'source': 'team_results_365', 'path': TEAM_RESULTS_FILE,
                            'read_at_utc': (archive_meta or {}).get('read_at_utc'),
                            'partial': bool((archive_meta or {}).get('partial')),
                            'rows_from_archive': len(extra)}
    if conflicts:
        block['conflicts'] = conflicts
    doc.setdefault('form', {})[side] = block
    return True


def form_absence_from_centre(doc, rec, index, seen):
    """Why a side has no form, when it has none: no history, or a team the centre does not carry.

    `insufficient_history` carries the number, so "no results behind this team yet" is a count and not a guess.
    `team_not_in_centre` is the other case and it is not the same fact: the centre names the team nowhere. Both
    start with the state token, like every other reason in this file, so `absent_says_why` reads them.
    """
    missing = form_sides_missing(doc)
    if not missing:
        return None
    states, counts = [], {}
    for side in missing:
        key = team_form_key(rec, side)
        if key not in seen:
            states.append('team_not_in_centre')
            counts[side] = 'team_not_in_centre'
            continue
        states.append('insufficient_history')
        counts[side] = len([x for x in index.get(key, ()) if x[0] < str(rec.get('kickoff_utc') or '')])
    state = states[0] if len(set(states)) == 1 else 'insufficient_history'
    if len(missing) == 2:
        return ('%s: the centre holds no finished match before this one for either team (home %s, away %s)'
                % (state, counts['home'], counts['away']))
    return ('%s: the centre holds no finished match before this one for the %s team (%s)'
            % (state, missing[0], counts[missing[0]]))


def set_form_side(doc, rec, side, team_blocks):
    """Publish one side's last five from its team block, and say which identity the block was found under."""
    tb, field, tid = side_team_block(rec, side, team_blocks)
    if not (tb and tb.get('form')):
        return False
    team_ar = rec.get('home_ar') if side == 'home' else rec.get('away_ar')
    fb = form_block(tb['form'], tb.get('source_url'), tb.get('read_at_utc'), team_ar, tb.get('name_latin'))
    if not fb:
        return False
    doc.setdefault('form', {})[side] = fb
    if field != '%s_fotmob_id' % side:
        doc.setdefault('form_identity', {})[side] = {
            'used': field, 'team_id': tid,
            'why': 'the centre records no fotmob id for this side, so the team id the fixture carries was used'}
    return True


UNREAD_FILE = 'data/team_blocks_unread.json'


def team_blocks_map(index, read=None):
    """The team blocks the index names, and the ones it names that could not be read.

    The map was built with `if b:` and nothing else. A block the index named that failed to load in a cycle
    disappeared from the map, the form loop found no block for that side, and no line anywhere said a page had been
    named and not read - the hole was silent, which is worse than a named failure. The blocks that could not be read
    are returned instead of dropped, and the cycle writes them down.
    """
    read = read or load
    blocks, unread = {}, []
    for tid, meta in ((index or {}).get('teams') or {}).items():
        path = (meta or {}).get('file') or os.path.join('team_blocks', '%s.json' % tid)
        b = read(path)
        if isinstance(b, dict) and b:
            blocks[str(tid)] = b
        else:
            unread.append({'team_id': str(tid), 'file': path,
                           'why': 'the index names this block and it could not be read in this cycle'})
    return blocks, unread


def write_team_blocks_unread(unread, path=None):
    """Write the blocks this cycle could not read, and remove the record when there were none.

    A record left behind by an old run reads as a failure that is still happening, so the file goes when the
    condition does. A file that is written and never committed says nothing to the next reader, so the lane's commit
    step stages it - and stages the removal, because a record on main that nothing clears reads as permanent.
    """
    path = path or os.path.join(ROOT, UNREAD_FILE)
    if not unread:
        if os.path.exists(path):
            os.remove(path)
        return 0
    doc = {'schema': 'team-blocks-unread/1',
           'written_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
           'count': len(unread), 'blocks': unread}
    os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    return len(unread)


def record_form_absence(doc, home_id, away_id, team_blocks, unread=None, row_built_at=None):
    """Write the per-side form reasons into the document's own `absent` map, and say how many were written.

    A side left blank by a block the cycle could not read also says when the row a reader is looking at was built.
    `needs a rebuild` with no date reads the same whether the row is an hour old or two days old. The date goes
    inside `absent` and not on a key of its own: `absent` is the map a row carries with it when the published file
    is taken from the previous build, and a new top-level key does not travel with it - which loses the date on
    exactly the rows that need it.
    """
    written = 0
    unread = set(str(t) for t in (unread or ()))
    for key, why in form_absent_by_side(doc, home_id, away_id, team_blocks, unread).items():
        doc.setdefault('absent', {})[key] = why
        written += 1
        side = key.split('.', 1)[1]
        tid = str(home_id if side == 'home' else away_id or '')
        if tid and tid in unread:
            doc['absent']['form.%s_block' % side] = tid
            doc['absent']['form.%s_built_at' % side] = str(row_built_at or '')
    return written


def form_absent_by_side(doc, home_id, away_id, team_blocks, unread=None):
    """Why each side of the form is blank, told per side instead of for the whole field.

    `absent['form']` answers for the field, so a fixture that published one team's last five counted as present
    and said nothing about the other team - 117 published fixtures on 2026-12-10, none of them carrying a reason.
    A reader looking at the blank half had nothing to read. Each blank side now names the state that left it
    blank, in the same three states `form_absent_reason` already tells apart.
    """
    have = doc.get('form') or {}
    unread = set(str(t) for t in (unread or ()))
    out = {}
    for side, tid in (('home', home_id), ('away', away_id)):
        if have.get(side):
            continue
        tid = str(tid) if tid else ''
        if not tid:
            out['form.%s' % side] = 'no_fotmob_team_id'
            continue
        if tid in unread:
            out['form.%s' % side] = 'team_page_unread_this_cycle'
            continue
        tb = team_blocks.get(tid)
        if not isinstance(tb, dict):
            out['form.%s' % side] = 'no_team_page'
        elif not tb.get('form'):
            out['form.%s' % side] = 'team_page_without_form'
        else:
            out['form.%s' % side] = 'team_page_has_form_not_published'
    return out


FORM_SIDE_ABSENT = {
    'home': 'no_block_for_home_side',
    'away': 'no_block_for_away_side',
    'both': 'no_block_for_both_sides',
}


def form_sides_missing(doc):
    """The sides of the form block that carry no last-five rows."""
    form = doc.get('form') or {}
    return [side for side in ('home', 'away') if not ((form.get(side) or {}).get('last5'))]


def form_absence(doc, home_id, away_id, team_blocks):
    """Why a row has no form, whichever side of it is missing, or None when both sides carry one.

    The reason was written only when the whole block was missing, so a row whose
    form came for one side and not the other published with no `absent.form` at all - the reader saw an empty
    half and no state, and could not tell a data gap from a branch nobody covers. Measured on the published
    tree at 9bbe56fc: 117 rows carried form for one side only and none of them said why; every row missing the
    whole block (439) did. The three states of a missing block are still named by form_absent_reason(); a block
    that is present and short one side says which side it is short of.
    """
    form = doc.get('form') or {}
    missing = form_sides_missing(doc)
    if not missing:
        return None
    if not form:
        return form_absent_reason(home_id, away_id, team_blocks)
    return FORM_SIDE_ABSENT['both' if len(missing) == 2 else missing[0]]


def drop_past_next_match(doc, now=None):
    """A team's `next_match` whose kickoff has passed is not published, on a carried document too.

    "Next" is a claim about the clock, and the block is only rebuilt when the team page is read again. A fixture
    outside the read window is never read again, so a guard that lives in the builder never sees its carried block:
    measured on the served set at 2026-12-10T08:03:47Z, all 1175 `teams.*.next_match` blocks carried a read from
    2026-12-06 or 2026-12-09, and 452 of them named a kickoff that had already passed, across 340 documents. The
    document is the thing that ships, so the rule runs here, on whatever block it carries: the block goes and the
    team says why with `next_match_absent`. Its provenance entry goes with it, because a source entry for a block
    that is not published is a read time for a field the file does not carry.

    A date that does not read as a time is not a past date: nothing is dropped on a parse failure.
    """
    stamp = now if now is not None else time.time()
    dropped = 0
    for side in ('home', 'away'):
        tb = ((doc or {}).get('teams') or {}).get(side)
        if not isinstance(tb, dict):
            continue
        nxt = tb.get('next_match')
        if not isinstance(nxt, dict):
            continue
        when = _epoch(nxt.get('date'))
        if when is None or when > stamp:
            continue
        tb.pop('next_match', None)
        prov = tb.get('provenance')
        if isinstance(prov, dict):
            prov.pop('next_match', None)
        tb['next_match_absent'] = 'kickoff_passed'
        dropped += 1
    return dropped


def drop_past_next_match_in_carried(carried, docs, load_doc, now=None):
    """The clock rule reaches a carried document too, because a carried document is written by this build.

    `drop_past_next_match` runs in the write loop, and the write loop only visits the documents in `docs` - the ones
    this cycle built. A row the cycle did not rebuild keeps the file the last build wrote, so its `next_match` never
    meets the rule, however long ago the kickoff passed. Measured on the served set at 2026-12-10T08:57:39Z: after
    the write-loop rule had run, 51 blocks still named a kickoff that had passed, and every one of them sat in a
    `carried_forward` document - fixtures outside the read window, which no future build will rebuild.

    Loading the carried document and handing it to the write loop puts it through the same passes as a rebuilt one,
    which is the point of those passes: each is written to run on the document that ships, so a second run over a
    document they already shaped changes nothing. A document that cannot be loaded is left alone, and a carried row
    the cycle did rebuild is not loaded at all - its built document is the newer one.
    """
    wrote = []
    for mk in carried:
        if mk in docs:
            continue
        doc = load_doc(mk)
        if not isinstance(doc, dict):
            continue
        if not drop_past_next_match(doc, now=now):
            continue
        docs[mk] = doc
        wrote.append(mk)
    return wrote


CITY_AR_PATH = os.path.join(ROOT, 'data', 'city_names_ar.json')


def load_city_ar(path=None):
    """Arabic city names, keyed by the Latin value the pages carry. Empty when the file is missing."""
    try:
        with open(path or CITY_AR_PATH, encoding='utf-8') as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return {}
    return {c['from']: c for c in (doc.get('rows') or []) if c.get('from') and c.get('to')}


def apply_city_names(doc, table=None):
    """Give a city the Arabic name an Arabic page states for it, or say in the document why it has none.

    The city arrived in Latin from a page that never had an Arabic name for it, and the screen is Arabic. A city
    name is not invented here: it comes from `data/city_names_ar.json`, and a city the table does not hold is
    published with `city_ar_absent` written, so a Latin city is a stated fact and not an oversight.
    """
    table = load_city_ar() if table is None else table
    counts = {'filled': 0, 'absent': 0}

    def walk(node):
        if isinstance(node, dict):
            city = node.get('city')
            if isinstance(city, str) and city and not node.get('city_ar'):
                row = table.get(city) or table.get(city.split(',')[0].strip())
                if row:
                    node['city_ar'] = row['to']
                    node['city_ar_source'] = 'source'
                    # 2026-12-11 (parent): a row that states the name does not also state that it has none. This
                    # function skipped a node that already had `city_ar` and left the note a previous cycle wrote
                    # standing, so 70 documents carried both on the served set at 05:19:06Z.
                    node.pop('city_ar_absent', None)
                    prov = node.setdefault('provenance', {})
                    entry = {'source': 'ar.wikipedia article title'}
                    if row.get('source_url'):
                        entry['source_url'] = row['source_url']
                    if row.get('read_at_utc'):
                        entry['read_at_utc'] = row['read_at_utc']
                    prov['city_ar'] = entry
                    counts['filled'] += 1
                elif not node.get('city_ar_absent'):
                    node['city_ar_absent'] = 'no_arabic_page'
                    counts['absent'] += 1
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(doc)
    return counts


COUNTRY_AR_PATH = os.path.join(ROOT, 'data', 'country_names_ar.json')


def load_country_ar(path=None):
    try:
        with open(path or COUNTRY_AR_PATH, encoding='utf-8') as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return {}
    return {c['from']: c for c in (doc.get('rows') or []) if c.get('from') and c.get('to')}


def apply_country_names(doc, table=None):
    """The same contract as `apply_city_names`, one field over: an Arabic name from a page, or a written reason."""
    table = load_country_ar() if table is None else table
    counts = {'filled': 0, 'absent': 0}
    ar = re.compile('[\u0600-\u06FF]')

    def walk(node):
        if isinstance(node, dict):
            country = node.get('country')
            if isinstance(country, str) and country and not ar.search(country) and not node.get('country_ar'):
                row = table.get(country)
                if row:
                    node['country_ar'] = row['to']
                    node['country_ar_source'] = 'source'
                    node.pop('country_ar_absent', None)
                    prov = node.setdefault('provenance', {})
                    entry = {'source': 'ar.wikipedia article title'}
                    if row.get('source_url'):
                        entry['source_url'] = row['source_url']
                    if row.get('read_at_utc'):
                        entry['read_at_utc'] = row['read_at_utc']
                    prov['country_ar'] = entry
                    counts['filled'] += 1
                elif not node.get('country_ar_absent'):
                    node['country_ar_absent'] = 'no_arabic_page'
                    counts['absent'] += 1
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(doc)
    return counts


def a_reason_the_value_contradicts(doc):
    """Take off the note that says a name is missing when the name is on the same row.

    A carried row is the copy a previous build wrote, so the note it wrote when the value had no Arabic survives
    cycles in which the value now has one. Measured on the served set at 2026-12-11T05:19:06Z: 70 documents carried
    `city_ar` beside `city_ar_absent`. The screen reads `city_ar` and shows the name, but the record states two
    things about one value, and a record that contradicts itself is not a record. Returns how many notes were taken
    off.
    """
    pairs = (('city_ar', 'city_ar_absent'), ('country_ar', 'country_ar_absent'))
    removed = 0

    def walk(node):
        nonlocal removed
        if isinstance(node, dict):
            for ar_field, absent_field in pairs:
                if node.get(ar_field) and absent_field in node:
                    node.pop(absent_field)
                    removed += 1
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(doc)
    return removed


def settle_city_and_country_names(doc, city_table=None, country_table=None):
    """The naming rule on the document that ships, whichever path assembled it.

    `apply_city_names` and `apply_country_names` run where a row is rebuilt. A carried row never passes them again,
    so a field that arrived inside a carried block kept no Arabic name and no reason at all: 215 `teams.*.city`
    fields across 136 documents on the served set at 2026-12-11T05:19:06Z. The rule that a Latin value says why it
    is Latin has to reach the copy that ships, or the copy that ships is the exception to it.
    """
    city_table = load_city_ar() if city_table is None else city_table
    country_table = load_country_ar() if country_table is None else country_table
    city = apply_city_names(doc, city_table)
    country = apply_country_names(doc, country_table)
    return {'filled': city['filled'] + country['filled'],
            'absent': city['absent'] + country['absent'],
            'contradicted': a_reason_the_value_contradicts(doc)}


def ensure_name_ar_reason(doc):
    """A Latin name on an Arabic screen is a fact with a reason, not a gap somebody forgot to fill.

    Every block that carries `name_latin` and no Arabic name gets `name_ar_absent` written, so a reader of the
    document can tell "the source gave no Arabic" from "this build lost it". The same rule the city and the country
    now follow, applied to the names themselves.
    """
    counts = {'written': 0}
    WATCHED = ('venue', 'referee', 'coaches')

    def walk(node, watched=False):
        if isinstance(node, dict):
            if watched and node.get('name_latin') and not node.get('name_ar') and not node.get('name_ar_absent'):
                node['name_ar_absent'] = 'not_published'
                counts['written'] += 1
            for k, v in node.items():
                walk(v, watched or k in WATCHED)
        elif isinstance(node, list):
            for v in node:
                walk(v, watched)

    walk(doc)
    return counts


def strip_generated_in_carried(carried, docs, load_doc):
    """The close reaches a carried document too, because the close is about the file that ships.

    `strip_generated_names` runs in the write loop, and the write loop only visits the documents in `docs` - the
    ones this cycle built. A row the cycle did not rebuild keeps the file the last build wrote, so 641 of the 1,056
    served files would have gone on publishing a rule-built Arabic name after the rule was closed, and nothing in
    the build would ever have touched them. Loading the carried document and handing it to the same pass puts it
    through the rule once; a second run over a document the pass already shaped changes nothing, which is what
    makes it safe to run on every cycle. Same shape as `drop_past_next_match_in_carried`, for the same reason.

    Returns the keys it changed.
    """
    wrote = []
    for mk in carried:
        if mk in docs:
            continue
        doc = load_doc(mk)
        if not isinstance(doc, dict):
            continue
        if not any(strip_generated_names(doc).values()):
            continue
        docs[mk] = doc
        wrote.append(mk)
    return wrote


def apply_form_absence(doc):
    """Make the row's own `absent.form` agree with the block it is about to publish.

    A stopped row publishes the last published block, which can carry one side while
    the build that stopped it had both - so the reason written against the built row describes a block that is
    not the one shipping. This runs on the document that actually gets written, last, so the state and the block
    come from the same place. A block that is present and short a side names the side; a row with no block keeps
    the reason the build gave it.
    """
    absent = doc.get('absent')
    if not isinstance(absent, dict):
        absent = {}
        doc['absent'] = absent
    missing = form_sides_missing(doc)
    if not missing:
        absent.pop('form', None)
        return None
    if doc.get('form') and not absent.get('form'):
        # only when the build wrote no reason of its own. `form` is computed from the centre now, and its reason
        # names the fact that stopped it (`insufficient_history` with the count) - a bare side code here would
        # overwrite that with a sentence about a page nobody read.
        absent['form'] = FORM_SIDE_ABSENT['both' if len(missing) == 2 else missing[0]]
    return absent.get('form')


def absent_reason(read_now, can_state=True, probed=False, not_probed_why='not_probed'):
    """Why a field is absent, told by the source that owns the field rather than by the fixture.

    `probed_empty` used to mean "some page for this fixture was read", so a fixture
    with a lineup and no team page said its form page had been read and carried nothing. Three facts, apart:
      probed_empty - the page that states this field was read for this fixture, and it did not carry the field
      not_probed   - that page has not been read; a promise to read it
      not_read_this_cycle - the fixture has been read, but not this field's page, in this cycle
      no_source    - no source can state this field for this fixture at all (a fixture with no team id has no
                     team page to read, so its form can never arrive from there)
    `probed: true` on a row and `not_probed` on one of its fields said opposite
    things about the same fixture - the row said a page had been read for it, the field said none had. The
    row-level fact is carried across cycles (see `probed` in main); this reason was rebuilt from this cycle's
    reads alone, so a field read in an earlier cycle came back saying it had never been read. A probed row now
    says `not_read_this_cycle` for a field whose page was not read now. A row that is not probed keeps saying
    `not_probed`: there the word is true.
    """
    if read_now:
        return 'probed_empty'
    if can_state is False:
        return 'no_source'
    if probed:
        return 'not_read_this_cycle'
    if not_probed_why:
        return not_probed_why
    return 'not_probed'


# checked_absent is a coverage statement: the row says a source-grounded reason the field cannot be shown.
# held_by_stop is not one of these: this build proved the field and did not publish it, so it counts as missing.
# `CHECKED_ABSENT_REASONS` stood here. It was a second vocabulary for the same fact and the two disagreed:
# it accepted `goals_missing` and not `goals_published_in_centre`, so a row carrying a written source reason
# counted as a defect. `field_state` reads `SOURCE_ANSWER_TOKENS`, `READ_ACT_TOKENS` and `LOSS_TOKENS` now -
# the same three families `reason_bucket` reads - and there is one list per fact.


HAS_FIELDS = ('venue', 'referee', 'round', 'coaches', 'form', 'h2h', 'stats', 'goals',
              'teams', 'players', 'table_full', 'team_rating')

# The club rating's only source is a FotMob team page the owner excludes, so the block is never published and
# every row has to say that. One sentence in one place: the build writes it on a row it builds and the backfill
# writes it on a row it did not rebuild, so the 785 rows that already said it and the 257 that said nothing can
# no longer drift apart. `not_permitted_source` is the token the counter reads.
# Owner 2026-12-18 (parent 02:42 Cairo): the ban is off, so the reason may not claim one. Measured on the served
# documents at 02:43Z: 881 of them carried the old sentence, which said the rating's only source was a page "this repo
# excludes" - false since 2026-12-13. The absence is still real, and the reason below says it instead of naming a ban
# that does not exist.
TEAM_RATING_ABSENT = ('not_read: no source this build reads states a club rating for this fixture, so the block is '
                      'not published')


def hoist_global_absent(rows):
    """Take a block no source can state out of every row and into one statement about the file.

    Owner 2026-12-13 (parent): `team_rating` is read only from a FotMob team page this repo excludes, so no row can
    ever carry it, and the same sentence was written into `absent` on 806 rows - measured on the served index at
    2026-12-13T12:54Z: the word appears 4,567 times in a 6.1 MB file, and 806 of those are the reason itself.
    Deleting it would lose the reason; moving it states the reason once, at the level where it is true for every
    row, and leaves each row with the eleven blocks the coverage counter measures.
    """
    moved = 0
    for row in (rows or {}).values():
        if not isinstance(row, dict):
            continue
        absent = row.get('absent')
        if isinstance(absent, dict) and 'team_rating' in absent:
            absent.pop('team_rating')
            moved += 1
        reasons = row.get('absent_reason')
        if isinstance(reasons, dict) and 'team_rating' in reasons:
            reasons.pop('team_rating')
    return moved


def global_absent_block(moved):
    """The one statement the rows no longer repeat. A reason moved is still a reason stated."""
    return {
        'rule': 'a block no source this repo may read can state is written here once, not on every row',
        'team_rating': {
            'reason': TEAM_RATING_ABSENT,
            'state': 'not_read',
            'rows_that_stated_it': moved,
            'note': ('the club rating\'s only source is a FotMob team page this repo excludes, so no row can carry '
                     'the block; the reason used to be repeated on every row and is stated once here'),
        },
    }

# Blocks a stopped row carries when this build read them from a published source. `HAS_FIELDS` is the blocks
# the stop rule judges; these are the blocks that arrived beside them, and a stop that withheld them would be
# dropping a value the build is holding, not guarding against an invention.
CARRIED_BLOCKS = ('player_stats', 'lineups', 'channel', 'commentators', 'standings', 'scorers')
TEAM_CARRIED_BLOCKS = ('table_full', 'team_rating', 'top_scorer', 'assists_leader')


def stats_conflicts_carried(kept_stats, built_stats):
    """The disagreements this build read, added to a stopped row that already serves a `stats` block.

    A stop withholds a value the build cannot prove; a conflict is the record that two pages stated different
    values, which is not a value and cannot be withheld for lack of proof - it is the proof. The stop path carried
    a block only when the published row had none, so a row whose published document already held `stats` kept the
    old block and the disagreement this build read never arrived. Measured on the served tree 2026-12-13 19:09:
    27 conflicts recorded by the stats lane, 14 published, 13 not delivered, every one of them on a stopped row
    whose `stats` block was already there. Nothing here overwrites a value: an entry the published block already
    carries for a key wins, and only keys it does not name are added.
    """
    if not isinstance(kept_stats, dict) or not isinstance(built_stats, dict):
        return None, []
    held = kept_stats.get('conflicts') or []
    have = {c.get('key') for c in held if isinstance(c, dict)}
    extra = [c for c in (built_stats.get('conflicts') or [])
             if isinstance(c, dict) and c.get('key') not in have]
    if not extra:
        return None, []
    return list(held) + extra, [c.get('key') for c in extra]


def team_blocks_carried(kept_teams, built_teams):
    """The per-side team blocks this build read, added to a stopped row that does not carry them yet.

    `teams` is one of the blocks a stopped row keeps, so a side the published row already has wins the merge
    and only the blocks it is missing are filled. Each of these blocks states its own source and read time, so
    carrying one adds a stated value and never overwrites a value the published row carries.
    """
    if not isinstance(kept_teams, dict) or not isinstance(built_teams, dict):
        return None, []
    out = dict(kept_teams)
    carried = []
    for side, block in built_teams.items():
        if not isinstance(block, dict):
            continue
        have = out.get(side)
        if not isinstance(have, dict):
            out[side] = block
            carried.extend((k, side) for k in TEAM_CARRIED_BLOCKS if block.get(k))
            continue
        missing = {k: block[k] for k in TEAM_CARRIED_BLOCKS if block.get(k) and not have.get(k)}
        if not missing:
            continue
        merged = dict(have)
        merged.update(missing)
        provenance = dict(have.get('provenance') or {})
        for key in missing:
            if (block.get('provenance') or {}).get(key):
                provenance[key] = block['provenance'][key]
        if provenance:
            merged['provenance'] = provenance
        out[side] = merged
        carried.extend((k, side) for k in missing)
    return (out if carried else None), carried


def has_counts(index_rows):
    """How many rows serve each block, counted off the rows as they are served.

    One function, called twice: the index's count is read here and read again after the write loop, because a guard
    in that loop can still flip a row's `has` - `drop_goals_that_contradict_the_score` clears `has.goals` on a row
    whose list contradicts its score. 2026-12-10: the count was taken before the loop and the served index said
    `counts.goals` 383 while 371 rows claimed a goal list, so the file contradicted itself by twelve rows.

    A stopped row does not carry the key, and reading it with [] crashed the whole
    build on one row - the guard above never ran because the build died two lines earlier. A stopped row is not
    probed, and "not probed" is not "probed and false": `.get(..., False)` says the first, `r['probed']` assumed
    the second.
    """
    counts = {f: sum(1 for r in index_rows.values() if (r.get('has') or {}).get(f)) for f in HAS_FIELDS}
    counts['city'] = sum(1 for r in index_rows.values() if r.get('has_city'))
    counts['probed'] = sum(1 for r in index_rows.values() if r.get('probed', False))
    return counts


def block_witness(value):
    """Whether a block names at least one page it was read from.

    A block whose every row carries an empty `source_urls` is a value with no
    page behind it. `goals` was the one block type that could publish that way - venue, referee and coaches carry
    `provenance.<field>.source_url`, h2h and stats carry `sources[]` - so ten rows whose goals had been removed
    for want of a witness came back on the next cycle carrying a block that named no page at all.
    """
    stack = [value]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            for k, v in node.items():
                if k in ('source_url', 'url') and isinstance(v, str) and v.strip():
                    return True
                if k == 'source_urls' and isinstance(v, list) and any(str(x).strip() for x in v):
                    return True
                if k == 'sources' and isinstance(v, list) and any(
                        isinstance(x, dict) and str(x.get('url') or x.get('source_url') or '').strip()
                        for x in v):
                    return True
                stack.append(v)
        elif isinstance(node, list):
            stack.extend(node)
    return False


def field_path_resolves(doc, path):
    """Whether a dotted path names a value the document carries."""
    node = doc
    for part in str(path).split('.'):
        if isinstance(node, dict):
            if part not in node:
                return False
            node = node[part]
        elif isinstance(node, list):
            try:
                node = node[int(part)]
            except (ValueError, IndexError, TypeError):
                return False
        else:
            return False
    return node is not None


def reject_non_field_names(doc, prev_doc):
    """`stopped.fields` may name only a path that carries a value. A build flag is not a field.

    `stats_corrected_on_stopped_row` is a boolean this build writes about its own
    work, and the stop rule reads every leaf of the previous document as a field - so the flag was published
    inside `stopped.fields` as though a source had failed to state it, with a written reason beside it. A name
    that is a build flag, or that resolves to nothing in the document the stop is about, is rejected here, out
    loud, and its reason with it.
    """
    st = doc.get('stopped')
    if not isinstance(st, dict):
        return []
    named = list(st.get('fields') or [])
    bad = [f for f in named if f.split('.')[0] in BUILD_METADATA]
    if isinstance(prev_doc, dict) and prev_doc:
        bad += [f for f in named if f not in bad and not field_path_resolves(prev_doc, f)]
    if not bad:
        return []
    kept = [f for f in named if f not in bad]
    if kept:
        st['fields'] = kept
        if isinstance(st.get('reasons'), dict):
            st['reasons'] = {k: v for k, v in st['reasons'].items() if k not in bad}
    else:
        doc.pop('stopped', None)
    for f in bad:
        (doc.get('absent') or {}).pop(f, None)
    doc['rejected_stop_names'] = list(bad)
    return bad


def refuse_unwitnessed_return(doc, prev_row, prev_doc):
    """A field removed for want of a witness may not come back without one.

    Ten rows whose goals were removed as `removed_unwitnessed` came back on the
    next cycle carrying a goals block whose every row had `source_urls: []`, and the reason went with it - so the
    removal meant nothing and a row travels between two states every cycle. The gate reads the reason from the row
    this build replaces, and a block only restores the field when it names a page: `goals` is the one block type
    that could publish without one (venue, referee and coaches carry `provenance.<field>.source_url`, h2h and
    stats carry `sources[]`). A block the previous published document already carried is not a return.
    """
    refused = {}
    prev_absent = (prev_row or {}).get('absent') or {}
    for f in HAS_FIELDS:
        if prev_absent.get(f) != 'removed_unwitnessed' or not doc.get(f):
            continue
        if (prev_doc or {}).get(f) or block_witness(doc.get(f)):
            continue
        rows = len(doc.get(f) or [])
        doc.pop(f, None)
        doc.setdefault('absent', {})[f] = 'removed_unwitnessed'
        refused[f] = ('this field was removed for want of a witness and the block this build would publish names '
                      'no page (%d row(s)); the block is not published and the reason stands' % rows)
    if refused:
        doc['unwitnessed_return_refused'] = dict(doc.get('unwitnessed_return_refused') or {}, **refused)
    return refused


def path_carries_value(doc, path):
    """Whether a dotted path names a value the document carries - `field_path_resolves`, but an empty string, an
    empty list and an empty dict are not a value."""
    node = doc
    for part in str(path).split('.'):
        if isinstance(node, dict):
            if part not in node:
                return False
            node = node[part]
        elif isinstance(node, list):
            try:
                node = node[int(part)]
            except (ValueError, IndexError, TypeError):
                return False
        else:
            return False
    return node not in (None, '', [], {})


def restate_same_source(old, new):
    """Whether `new` is the block `old` already publishes, read again from the same page.

    A stopped row publishes the last version of every field it could not prove this cycle. When this build did
    read the field again from the page the published value already cites, the two blocks are one value with two
    read times: keeping the older one publishes a read time that is no longer true, and the row's own
    `absent_dropped` then says no source stated a field it has just read. A block is taken only when every value
    but the read time is identical and every source url is the same; anything that differs is held.
    """
    if not isinstance(old, dict) or not isinstance(new, dict):
        return False

    def strip(node):
        if isinstance(node, dict):
            return {k: strip(v) for k, v in node.items() if k not in ('read_at_utc', 'read_at')}
        if isinstance(node, list):
            return [strip(v) for v in node]
        return node

    def urls(node, acc):
        if isinstance(node, dict):
            for k, v in node.items():
                if k in ('source_url', 'url') and isinstance(v, str):
                    acc.add(v)
                else:
                    urls(v, acc)
        elif isinstance(node, list):
            for v in node:
                urls(v, acc)
        return acc

    def newest(node):
        best = ''
        if isinstance(node, dict):
            for k, v in node.items():
                if k in ('read_at_utc', 'read_at') and isinstance(v, str):
                    best = max(best, v)
                else:
                    best = max(best, newest(v))
        elif isinstance(node, list):
            for v in node:
                best = max(best, newest(v))
        return best

    seen_old, seen_new = urls(old, set()), urls(new, set())
    if not seen_old or seen_old != seen_new:
        return False
    if strip(old) != strip(new):
        return False
    return newest(new) > newest(old)


def stale_absent_dropped(doc, absent):
    """Remove a missing-reason for a field that carries a value, and say on the row that it went.

    A value and a reason it is missing cannot both be true. The value is what a page said; the reason is what an
    older read said, and it is the one that has to go - with the reason kept in `absent_dropped` so the removal
    is auditable rather than silent.

    A field removed for want of a witness is the one exception, and it is settled before this runs:
    `refuse_unwitnessed_return` drops a block that would restore such a field with no page behind it, so by the
    time this loop sees the row there is no value and the reason stays.
    """
    gone = {}
    for f in HAS_FIELDS:
        # A block is a value only when it carries something a screen can print, so the same test that decides
        # `has` decides here: a coaches block holding a photograph and no name is not a reason to drop the reason
        # the row gives for not serving a coach.
        has = block_has_value(f, doc.get(f))
        if f == 'form':
            # `form` answers for each side, not for the block: a block carrying one side is not a value that
            # denies the row's account of the side it is missing. This line dropped the reason
            # `form_absence()` had just written on every one-side row, which is why 117 published rows carried
            # a half block and no state.
            has = not form_sides_missing(doc)
        if has and (absent or {}).get(f):
            gone[f] = absent.pop(f)
    # The loop above read only the eight top-level block names, so a reason at a
    # nested path stood beside the value it denied - `referee.name_latin`, `status_365.value`,
    # `venue.country_code`. On the 09:10 file 174 documents carried both at the same path, 21 of them on a fixture
    # inside the live window. Every key in the map is now checked at its own path. The roots below are records of
    # what this build did or why a block was withheld, not values a page states, and `first_read` is a build stamp
    # the parent is still deciding about: none of them is touched here.
    for f in sorted((absent or {}).keys()):
        if f in gone or not (absent or {}).get(f):
            continue
        # A block name is the question the loop above already asked, with the test that a block is a value only
        # when it carries something printable. Asking it again here with "is the block non-empty" put the reason
        # back for dropping a coaches block that holds a photograph and no name.
        if f in HAS_FIELDS:
            continue
        root = str(f).split('.')[0]
        if root in NESTED_META or root in BUILD_METADATA:
            continue
        if root in ('absent_dropped', 'stats_withheld', 'unwitnessed_return_refused', 'first_read',
                    'goals_merged', 'legacy_keys'):
            continue
        if path_carries_value(doc, f):
            gone[f] = absent.pop(f)
    if gone:
        doc['absent_dropped'] = dict(doc.get('absent_dropped') or {}, **gone)
    return gone


def _fold_name(text):
    """The same name written twice, folded to the characters that carry meaning: spacing, tatweel and case
    are how a page typed it, not part of the name. Two values that fold equal are one name stated twice."""
    return re.sub(r'\s+', ' ', str(text or '').replace('\u0640', '')).strip().casefold()


def script_of(text):
    """Which script a value is written in, read off its characters: 'ar', 'la', or None when it is neither or both."""
    s = str(text or '')
    has_ar = bool(ARABIC_TEXT.search(s))
    has_la = bool(LATIN_TEXT.search(s))
    if has_ar and not has_la:
        return 'ar'
    if has_la and not has_ar:
        return 'la'
    return None


def a_star_row_asks_the_map_again(doc, names):
    """A carried star block asks the map again, because the map grew after the block was written.

    Measured 2026-12-11 on the documents written that hour: 1,267 star rows published `name_ar_absent: not_published`
    while `player_names_ar.json` held their Arabic name under the exact same Latin string. The block was not wrong
    when it was written - it is a carried copy of a team-block read taken before the map learned the name - and
    nothing asked again, so the name never arrived: the screen showed Latin for a player whose Arabic this tree
    already had. The same question `player_entry` asks, asked on the document that ships, so a carried block is not
    a copy that can never improve. The count is returned and printed: a sweep that reaches no row proves nothing.
    """
    if isinstance(names, tuple):
        exact, by_norm, by_id = (list(names) + [{}, {}, {}])[:3]
    else:
        exact, by_norm, by_id = (names or {}), {}, {}
    asked = filled = 0
    for side in ('home', 'away'):
        for row in ((doc.get('players') or {}).get(side) or {}).get('stars') or []:
            latin = str(row.get('name_latin') or '')
            if not latin or row.get('name_ar'):
                continue
            asked += 1
            cur, how = None, None
            pid = str(row.get('player_id') or '')
            if pid and pid in by_id:
                cur, how = by_id[pid], 'athlete_id'
            elif latin in exact:
                cur, how = exact[latin], 'exact_name'
            elif by_norm.get(norm(latin)):
                cur, how = by_norm[norm(latin)], 'folded_name'
            ar = cur.get('ar') if isinstance(cur, dict) else cur
            if not ar:
                continue
            row['name_ar'] = ar
            row['name_ar_source'] = 'source'
            row['name_ar_matched_by'] = how
            url = cur.get('source_url') if isinstance(cur, dict) else None
            if url:
                row['name_ar_source_url'] = url
            row.pop('name_ar_absent', None)
            filled += 1
    return {'asked': asked, 'filled': filled}


def a_field_states_the_language_it_is_in(doc):
    """A value is published under the field for the script it is written in, and the other field is left empty.

    A name reaches these fields from pages that answer in whatever language they are asked in, and from a centre
    that carries a name in one script only. The field was chosen by which one had room, so a Latin ground name
    could sit under `name_ar` and an Arabic referee under `name_latin`: a value claiming a language it is not in,
    which the screen then draws in a font that cannot render it. The script decides the field here, and the field
    that loses the value says why rather than holding a copy: a move when the other field is empty, a removal when
    the other field already states the same name, and nothing at all when the other field states a different one -
    two different names for one thing is a question for a person, not something to overwrite.
    """
    absent = doc.setdefault('absent', {})
    # how many `_ar` fields this document has, counted before anything is fixed: the number the guard reports, so a
    # document whose shape changes under it shows up as a drop in the count instead of as a quiet "nothing to fix".
    _fields_walked = len(arabic_fields.field_pairs(doc))
    blocks = []
    for path in ('venue', 'referee'):
        blk = doc.get(path)
        if isinstance(blk, dict):
            blocks.append((path, blk))
    for side in ('home', 'away'):
        for parent, path in (((doc.get('coaches') or {}), 'coaches.%s' % side),
                             ((doc.get('teams') or {}), 'teams.%s' % side)):
            blk = parent.get(side) if isinstance(parent, dict) else None
            if isinstance(blk, dict):
                blocks.append((path, blk))
    players = doc.get('players') or {}
    for side in ('home', 'away'):
        # the block is a dict with `stars` inside it, not a list of rows: the loop this replaces walked
        # `players.<side>` as a list, so it never reached a single star row and 2,699 of them kept a Latin name
        # under `name_ar` on 2026-12-11.
        block = players.get(side)
        rows = block.get('stars') if isinstance(block, dict) else block
        for i, p in enumerate(rows or []):
            if isinstance(p, dict):
                blocks.append(('players.%s.stars[%d]' % (side, i), p))
    moved, removed, conflicts = [], [], []
    for path, blk in blocks:
        ar = blk.get('name_ar')
        la = blk.get('name_latin')
        ar_script = script_of(ar)
        la_script = script_of(la)
        if ar_script == 'la':
            if la_script is None:
                blk['name_latin'] = ar
                prov = blk.get('provenance') or {}
                if isinstance(prov, dict) and 'name_ar' in prov:
                    prov['name_latin'] = prov.pop('name_ar')
                blk['provenance'] = prov
                blk.pop('name_ar', None)
                blk['name_ar_source'] = None
                blk['name_ar_absent'] = 'wrong_language'
                absent['%s.name_ar' % path] = ('the source states this field in Latin script, so the value is '
                                               'published under name_latin and no Arabic spelling is invented')
                moved.append('%s.name_ar' % path)
            elif _fold_name(la) == _fold_name(ar):
                blk.pop('name_ar', None)
                blk['name_ar_source'] = None
                blk['name_ar_absent'] = 'wrong_language'
                absent['%s.name_ar' % path] = ('the same name is already published under name_latin in the script '
                                               'it is written in')
                removed.append('%s.name_ar' % path)
            else:
                conflicts.append('%s.name_ar' % path)
        elif la_script == 'ar':
            if ar_script == 'ar' and _fold_name(ar) == _fold_name(la):
                blk['name_latin'] = None
                blk.pop('name_latin_script', None)
                prov = blk.get('provenance') or {}
                if isinstance(prov, dict):
                    prov.pop('name_latin', None)
                blk['provenance'] = prov
                absent['%s.name_latin' % path] = ('the source states this name in Arabic only, so it is published '
                                                  'under name_ar and no Latin spelling is invented')
                removed.append('%s.name_latin' % path)
            elif ar_script is None:
                blk['name_ar'] = la
                blk['name_ar_source'] = blk.get('name_ar_source') or 'source'
                blk['name_latin'] = None
                blk.pop('name_latin_script', None)
                absent['%s.name_latin' % path] = ('the source states this name in Arabic only, so the value is '
                                                  'published under name_ar and no Latin spelling is invented')
                moved.append('%s.name_latin' % path)
            else:
                conflicts.append('%s.name_latin' % path)
    # Owner rule 2026-12-11 (parent): "الحقل اللي اسمه `_ar` ممنوع يحتوي لاتيني". A mechanical rule, not a decision
    # per row, and the document carries it on every `_ar` field rather than on the name fields alone: the city
    # (1,088 rows), the country (438), a goal's assist, a lineup's team label, a competition name. The same three
    # outcomes as a name: the value moves to the field for its script when that field is empty, is dropped when the
    # other field already states it, and is dropped with a reason when there is nowhere to move it.
    # The rest of the document, through the one implementation of the rule this tree has: `arabic_fields.scrub`.
    # It returns the count of fields it looked at, and that count is carried out of here - a guard that walks no row
    # and reports nothing to fix is indistinguishable from a guard that is broken.
    rest = arabic_fields.scrub(doc, absent)
    moved += rest['moved']
    removed += rest['removed']
    dropped = rest['dropped']
    conflicts += rest['conflicts']

    if moved or removed or dropped:
        doc['name_language_fixes'] = {'moved': moved, 'removed': removed, 'dropped': dropped,
                                      'fields_scanned': _fields_walked}
    if conflicts:
        doc['name_language_conflicts'] = conflicts
    return {'moved': moved, 'removed': removed, 'dropped': dropped, 'conflicts': conflicts,
            'scanned': _fields_walked}


ENTITY_TEXT = re.compile(r'&(?:[a-zA-Z][a-zA-Z0-9]{1,10}|#[0-9]{1,6}|#x[0-9a-fA-F]{1,6});')
# A source that escaped its text twice hands over `&amp;quot;`, and one unescape leaves `&quot;` - still an
# entity on the screen, which is the whole thing this pass exists to stop. So the value is unescaped until it
# holds no entity pattern at all. A name with a literal ampersand ("أحمد & علي") has no pattern and stops at once,
# and the bound stops a page that hands over something pathological from looping.
ENTITY_PASSES = 5


def unescape_until_plain(value):
    """The value with every layer of escaping undone, or the value unchanged if there was nothing to undo."""
    out = value
    for _ in range(ENTITY_PASSES):
        if not ENTITY_TEXT.search(out):
            break
        nxt = html.unescape(out)
        if nxt == out:
            break
        out = nxt
    return out


def decode_entities_once(doc):
    """A page's HTML escaping is undone once before a name is published.

    A source hands its text over escaped, so a ground arrived as `استاد الملك عبد الله &quot;الإنماء&quot;` and the
    screen drew the entity itself. The value is unescaped once, in place, and the fields it changed are named on
    the row. Once only: a name that legitimately contains an ampersand must not be read as an entity twice.
    """
    fixed = []

    def walk(node, path):
        if isinstance(node, dict):
            for k in list(node):
                sub = '%s.%s' % (path, k) if path else str(k)
                child = node[k]
                if isinstance(child, str):
                    if ENTITY_TEXT.search(child):
                        new = unescape_until_plain(child)
                        if new != child:
                            node[k] = new
                            fixed.append(sub)
                else:
                    walk(child, sub)
        elif isinstance(node, list):
            for i, child in enumerate(node):
                sub = '%s[%d]' % (path, i)
                if isinstance(child, str):
                    if ENTITY_TEXT.search(child):
                        new = unescape_until_plain(child)
                        if new != child:
                            node[i] = new
                            fixed.append(sub)
                else:
                    walk(child, sub)

    walk(doc, '')
    if fixed:
        doc['entities_decoded'] = fixed
    return fixed


SELF_REFERENTIAL_RECORDS = ('stopped_removed', 'rejected_stop_names')


def collapse_self_referential_stop_records(doc):
    """Take back the removal records that were written about removal records, at any depth.

    A stop writes down what it took off the row in `stopped_removed`, and a name it refused to stop for in
    `rejected_stop_names`. Both were read back as published content (see NESTED_META), so a build that could not
    find the previous build's record named the record itself as a lost field and stopped the row for it - and the
    record of that stop went into the same map, one level deeper every cycle. Measured on the 2026-12-10 22:36Z
    index: 470 of 672 stopped rows were held by these paths alone, and 641 documents carried at least one entry
    that names a record rather than a field.

    Nothing a page stated is removed here. What goes is our own bookkeeping: an entry whose path starts with one
    of these two names describes the record, not the fixture, and the fixture it was written about has its real
    removals beside it. A row left with no stop field publishes again, which is what it would have done had the
    record never been read as a value.
    """
    gone = []

    def is_record(path):
        return str(path or '').split('.')[0] in SELF_REFERENTIAL_RECORDS

    st = doc.get('stopped')
    if isinstance(st, dict):
        keep = [f for f in (st.get('fields') or []) if not is_record(f)]
        if len(keep) != len(st.get('fields') or []):
            gone.extend(f for f in (st.get('fields') or []) if is_record(f))
            if keep:
                st['fields'] = keep
                if isinstance(st.get('reasons'), dict):
                    st['reasons'] = {k: v for k, v in st['reasons'].items() if k in keep}
            else:
                doc.pop('stopped', None)
    sr = doc.get('stopped_removed')
    if isinstance(sr, dict):
        for k in [k for k in sr if is_record(k)]:
            gone.append('stopped_removed.%s' % k)
            sr.pop(k, None)
        if not sr:
            doc.pop('stopped_removed', None)
    rn = doc.get('rejected_stop_names')
    if isinstance(rn, list):
        keep = [f for f in rn if not is_record(f)]
        if len(keep) != len(rn):
            gone.extend(f for f in rn if is_record(f))
            if keep:
                doc['rejected_stop_names'] = keep
            else:
                doc.pop('rejected_stop_names', None)
    return gone


def drop_build_mark_reasons(doc):
    """A reason written for a field this build writes about its own work is not a reason about the fixture.

    `value_changed_at`, `goals_witness.rule` and the rest are marks the build puts on its own output. A sentence
    saying such a field "was not restated this cycle" describes the build's bookkeeping, not a value a page
    stopped stating, and it outlives the defect that wrote it: five index rows still carried one long after their
    documents were clean, because a reason for a build mark is exactly what `stale_absent_dropped` leaves alone.
    It is removed here, with the removal recorded in `absent_dropped` so nothing goes quietly.
    """
    marks = tuple(BUILD_METADATA) + ('goals_witness',)
    dropped = {}
    for key in ('absent', 'absent_reason', 'dropped_reason'):
        m = doc.get(key)
        if not isinstance(m, dict):
            continue
        for f in sorted(m):
            if str(f).split('.')[0] in marks and str(m.get(f) or '').strip():
                dropped['%s.%s' % (key, f)] = m.pop(f)
    if dropped:
        doc['absent_dropped'] = dict(doc.get('absent_dropped') or {}, **dropped)
    return dropped


def coach_named(side):
    """Whether one side of a coaches block names a coach in either script."""
    side = side if isinstance(side, dict) else {}
    return any(str(side.get(k) or '').strip() for k in ('name_ar', 'name_latin'))


def block_has_value(field, value):
    """Whether a block holds something a screen can print.

    A block is not a value. `coaches` is built from a team page that also hands back the coach's photograph, so a
    page that gives the photo and no name leaves the block non-empty, and `bool(doc.get(field))` read that
    photograph as a coach: on the served index at 2026-12-10T02:09:48Z `coverage_counts.coaches.present` was 729
    while 725 rows named a coach on either side, and the four extra rows carried `photo` and nothing else. A venue
    asks the same question one level down: a block with a city and no ground name is not a ground. Booleans pass
    through, so the index's own `has` map can be read with this too.
    """
    if isinstance(value, bool):
        return value
    if not value:
        return False
    if not isinstance(value, dict):
        return True
    if field == 'coaches':
        return coach_named(value.get('home')) or coach_named(value.get('away'))
    if field == 'venue':
        return bool(str(value.get('name_ar') or '').strip() or str(value.get('name_latin') or '').strip())
    if field == 'referee':
        # 2026-12-12 (parent): `venue` and `coaches` each got a rule and `referee` got none, so a referee block holding
        # nothing but a Latin name read off a banned host counted as a referee. Measured on the served files at
        # 12:54Z: 8 of the 62 fixtures inside 72 hours published `coverage.referee.state: present` with no referee a
        # reader may use, and the same 8 documents carried no `absent.referee` either - one missing rule, two lies.
        return _referee_name_is_publishable(value)
    return True


def field_present(field, src):
    """Whether one field of the coverage vocabulary holds something, on a document or on an index row's has map.

    Two of the vocabulary's fields do not live at the top of the document: `table_full` sits under each side of
    `teams`, and `team_rating` is a field whose only source is excluded, so it never holds a value at all. A
    caller that asked `doc.get(field)` for either one read `None` on every row and counted the whole tree as
    missing - the absence had no name and the number said defect. The boolean case is the index's own has map,
    which is passed back in here so both callers ask one question.
    """
    if field == 'table_full':
        if isinstance(src, dict) and isinstance(src.get('table_full'), bool):
            return src['table_full']
        teams = (src or {}).get('teams')
        if isinstance(teams, bool):
            # The index's has map says the teams block in one boolean: `{"teams": true, ...}`. That boolean
            # answers for `teams` and for nothing under it. Returning it as the table's answer counted 242 rows
            # present whose documents carry no table at all, and made one file give three answers to one
            # question - `has.table_full` true on 0 rows, coverage_counts present on 858, and 616 documents
            # actually carrying the block. A field's `has` entry is the only thing that may answer for the
            # field; where it is absent the answer is no, and a reader that needs better asks the document.
            return False
        teams = teams or {}
        return any(isinstance((teams.get(side) or {}).get('table_full'), dict) for side in ('home', 'away'))
    if field == 'team_rating':
        if isinstance(src, dict) and isinstance(src.get('team_rating'), bool):
            return src['team_rating']
        return False
    return block_has_value(field, (src or {}).get(field))


def state_coach_photo_only(doc):
    """Say why a coaches block that carries a photograph and no name is not a coach.

    The block stays in the file: the photo is a real value with a page behind it. What changes is that the row
    stops counting it as a coach and states the reason, so the index counts the row checked_absent with a written
    reason instead of counting a photograph as a coach. A block that already states why it is absent keeps its own
    reason.
    """
    coaches = (doc or {}).get('coaches')
    if not isinstance(coaches, dict) or not coaches:
        return 0
    if coach_named(coaches.get('home')) or coach_named(coaches.get('away')):
        return 0
    if not isinstance(doc.get('absent'), dict):
        doc['absent'] = {}
    if not str(doc['absent'].get('coaches') or '').strip():
        doc['absent']['coaches'] = 'photo_without_a_name'
    doc.setdefault('absent_reason', {})['coaches'] = (
        'the coaches block carries a photograph and no name in either script, and a photograph is not a coach a '
        'screen can print')
    return 1


# The read record a removed row has to point at. Parent 2026-12-14: a ghost named by the builder is not evidence -
# the builder can write any excuse it likes. A drop is justified only when the row is absent from a source that was
# READ in this cycle, and the read says when and how many rows it returned. The stamp is the source artifact's own
# (match_center.json's updated_at), never the build clock, and `rows` is counted from that artifact.
CENTRE_READ = {}
GHOST_READ_MAX_AGE_H = 6
# A read taken this long before the cycle stamp is still this cycle's: the centre is assembled from artifacts that
# are read a few minutes apart. A read from the previous cycle is hours earlier, not minutes, and is refused.
GHOST_READ_EARLY_MIN = 30


def _ghost_read_ok(record, cycle_stamp=None):
    """True when this removal points at a read taken in this cycle that returned rows.

    The age is measured against the cycle, never the wall clock. Owner 2026-12-15 11:18 Cairo (parent): the builder
    hands every rule-dropped row `{'read': CENTRE_READ}` and the caller passed no stamp, so the age was taken from
    `utcnow()` - and a build that re-ran a cycle, or ran more than six hours after the centre was read, refused
    every rule-dropped row, returned 3 and wrote nothing. Measured on the guard's own test: a read at
    2026-12-14T08:00:00Z against today's clock was 27 hours old and the test was red from the day it was written.
    """
    if not isinstance(record, dict):
        return False
    if 'read' in record:
        record = record.get('read') or {}
        if not isinstance(record, dict):
            return False
    source = str(record.get('source') or '')
    read_at = str(record.get('read_at') or '')
    try:
        rows = int(record.get('rows') or 0)
    except (TypeError, ValueError):
        rows = 0
    if not source or not read_at or rows <= 0:
        return False
    try:
        at = datetime.datetime.strptime(read_at.replace('Z', ''), '%Y-%m-%dT%H:%M:%S')
    except ValueError:
        return False
    ref = cycle_stamp or datetime.datetime.utcnow()
    if isinstance(ref, str):
        try:
            ref = datetime.datetime.strptime(ref.replace('Z', ''), '%Y-%m-%dT%H:%M:%S')
        except ValueError:
            ref = datetime.datetime.utcnow()
    age_h = (ref - at).total_seconds() / 3600.0
    # positive age: the read is older than the cycle stamp, so it belongs to an earlier cycle. A caller with no
    # cycle stamp keeps the old six-hour window on both sides rather than silently refusing every drop.
    early_h = GHOST_READ_EARLY_MIN / 60.0 if cycle_stamp else GHOST_READ_MAX_AGE_H
    return -GHOST_READ_MAX_AGE_H <= age_h <= early_h


def coverage_lost(prev_idx, new_idx, ghosts_dropped=None, cycle_stamp=None):
    """The rows that carried a block last build and this one dropped without saying why.

    Row by row, because the counts cannot answer it: `checked_absent` falls at the same time as `present` when a
    row moves to `missing`, so a count-only rule read the correction as a loss. Measured 2026-12-10T11:22Z, the
    refusal that stopped the whole deep dataset for the day:

        {"goals": {"present": [383, 381], "checked_absent": [425, 418]}}

    Eight rows had moved - six out of checked_absent into missing, two out of present - and every one of them
    carried `absent.goals` (goals_published_in_centre six times, goals_fewer_than_score twice). Nothing was
    silent. The file that stayed published was the one reporting FEWER defects than the build had found, which is
    the opposite of what this guard is for: `missing` is the defect counter, and a row that says why belongs in
    it. So the question here is only whether the row said anything at all.

    A row is accounted for when it says why (`absent[field]`), when the classifier puts it in checked_absent, or
    when this build removed it by a written rule (`ghosts_dropped`) - and that last one only when the record names a
    read taken in THIS cycle (`cycle_stamp`, the stamp the centre was read at), not one measured against the clock.
    Anything else is a silent loss and refuses the write. When the previous index carries no per-row `has` maps, the
    count comparison is the only thing left and it is used as it was before.
    """
    lost = {}
    prev_rows = (prev_idx.get('matches') or {}) if isinstance(prev_idx, dict) else {}
    new_rows = (new_idx.get('matches') or {}) if isinstance(new_idx, dict) else {}
    _named = ghosts_dropped or {}
    if isinstance(_named, (set, list, tuple)):
        # a bare key carries no read record, so nothing can be checked and nothing is excused
        ghosts = set()
    else:
        ghosts = {k for k, v in _named.items() if _ghost_read_ok(v, cycle_stamp)}
    prev_counts = prev_idx.get('coverage_counts') or {}
    new_counts = new_idx.get('coverage_counts') or {}
    for field in COVERAGE_GATED_FIELDS:
        pv = prev_counts.get(field) or {}
        nv = new_counts.get(field) or {}
        p, n = int(pv.get('present') or 0), int(nv.get('present') or 0)
        removed = sum(1 for mk in ghosts if (((prev_rows.get(mk) or {}).get('has') or {}).get(field)))
        p = max(0, p - removed)
        if n >= p:
            continue
        if prev_rows and new_rows:
            unexplained = []
            for mk, row in prev_rows.items():
                if mk in ghosts or not ((row.get('has') or {}).get(field)):
                    continue
                nr = new_rows.get(mk)
                if nr is not None:
                    if (nr.get('has') or {}).get(field):
                        continue
                    if (nr.get('absent') or {}).get(field):
                        continue
                    if ((nr.get('coverage') or {}).get(field) or '') == 'checked_absent':
                        continue
                unexplained.append(mk)
            if unexplained:
                lost[field] = {'present': [p, n], 'rows': sorted(unexplained)[:12],
                               'rows_lost': len(unexplained)}
            continue
        accounted = int(nv.get('checked_absent') or 0) - int(pv.get('checked_absent') or 0)
        if accounted < (p - n):
            lost[field] = {'present': [p, n],
                           'checked_absent': [int(pv.get('checked_absent') or 0),
                                              int(nv.get('checked_absent') or 0)]}
    return lost


# The three-bucket split, and the rule that decides it. A reason token describes either **the act of reading**
# or **the source's answer**: the first means nobody knows, the second means somebody asked and was told no.
# Filing the first under the second is how a `missing` count came to mean "which fixtures have a readable page"
# instead of "what we lost" - `form` reported 41 missing on 2026-12-11T07:34:51Z and all 41 carried
# `insufficient_history`, which is a source saying "not enough matches", not a hole. `h2h` reported 467 and 458 of
# them were `no_meetings`. A counter that merges the two is answering a question nobody asked.
READ_ACT_TOKENS = frozenset({
    # 2026-12-12 (parent): no source was read for this field. A read act that did not happen, not a source answer.
    'source_not_read', UNVERIFIED_FINAL_GOALS,
    'not_probed', 'not_read_this_cycle', 'not_read', 'unrecorded', 'source_unreachable',
    'read_budget_exhausted',
    # A fixture the centre lists with no kickoff time cannot be read at all: nobody knows its value and no source
    # answered "no". It belongs with the read acts, not with the source's answers (owner 2026-12-12).
    'no_kickoff',
    # A fixture match_center.json does not carry is never read and never shown: nobody knows its value, and it is
    # not the source answering no (owner 2026-12-12).
    'not_in_centre',
    # The token every failed read is written with (`read_failed (365, TimeoutError): the game for this fixture could
    # not be read`). It is the same fact as `source_unreachable` - the read did not come back - and it was the one
    # read act missing from this family, so a timed-out read counted as a value the build threw away.
    'read_failed',
})
# The third family, and it is the reason this counter exists. `removed_unwitnessed` says a value the last build
# published was not witnessed leaving: not a read we never made and not a source that answered no. It had no
# bucket of its own for one build, and `reason_bucket` refused it loudly at the index-writing step rather than
# filing it under a word nobody chose - which is the behaviour this file wants from a counter.
LOSS_TOKENS = frozenset({'removed_unwitnessed'})
# `removed_unwitnessed` was in that set for a day and it does not belong there: every other token in it says
# something about the reading - the page was not read, the read did not come back, the budget ran out - while
# `removed_unwitnessed` says a value the last build published was not witnessed leaving. That is a loss, the one
# thing this counter exists to count, and filing it as "the block was never asked for" hid it: on the served
# index at 2026-12-11T09:07:36Z it was 27 referee rows, 27 h2h, 26 stats, 21 coaches, 10 round and 10 players.
# A row that lost a value keeps saying so, in `checked_absent`, where a reader can see it.
SOURCE_ANSWER_TOKENS = frozenset({
    # 2026-12-12 (parent): a source was read and named no referee. That is the source answering, so it buckets with
    # the other source answers and not with the defects.
    'source_read_none_named_one',
    'no_source', 'probed_empty', 'not_played', 'no_meetings', 'insufficient_history', 'not_in_match_stats',
    'no_standings_for_competition', 'team_not_in_the_table', 'not_permitted_source', 'source_not_permitted',
    # 2026-12-18 (parent 02:46): two words the writers already write and this list never read, so the counter filed
    # them as `missing` - the one state that reads as a defect of ours. Measured on match_details/index.json at
    # 00:46Z: referee counted 113 missing, and 86 of them carried `not_published` and 3 `not_stated_by_sources` -
    # both are the source answering "the page does not carry this", which is `checked_absent`, not a hole.
    'not_published', 'not_stated_by_sources',
    'no_fotmob_team_id', 'no_team_page', 'no_goals_in_a_0_0', 'goals_missing', 'goals_published_in_centre',
    'scored_match_without_goal_list', 'goals_fewer_than_score', 'source_does_not_cover',
    'no_block_for_home_side', 'no_block_for_away_side', 'photo_without_a_name', 'cited_page_is_another_match',
    # Moved here from `CHECKED_ABSENT_REASONS` on 2026-12-11, when the two lists became one. Everything in this
    # list is a source saying "no" in its own words; the read acts and the losses have their own lists above.
    'goals_more_than_score', 'name_matches_more_than_one_row', 'no_team_block', 'no_team_id', 'rows_unreadable',
    'team_not_in_centre', 'team_page_without_form',
    'not_applicable',
})
# `source_not_permitted` and `not_permitted_source` are one fact spelled two ways. Both are the source's answer,
# so both bucket as absent; renaming either is a separate change, and two spellings of one fact is how the next
# census ends up with a number that does not add up.


def state_a_reason_where_none_was_written(doc):
    """Every block that publishes nothing and explains nothing gets `reason_unrecorded`.

    2026-12-13 (parent): 116 of the 379 finished rows published no referee block and said nothing about why. The
    index called them `missing`, which it defines as a defect, and counted 120 rows with "no written reason" - and a
    blank is not a state, it is the absence of one. The build's own vocabulary now has the word for it, so a reader
    sees a value instead of a gap, and a block that goes missing again for a reason nobody has written says so.

    The coverage state is unchanged: `reason_unrecorded` is not a token `field_state` recognises, so the block still
    counts as `missing`. That is deliberate - the count of defects must not fall because the rows learned to say
    they have no reason.
    """
    absent = doc.get('absent')
    if not isinstance(absent, dict):
        absent = doc['absent'] = {}
    written = 0
    for block in COVERAGE_FIELDS:
        if doc.get(block) or str(absent.get(block) or '').strip():
            continue
        absent[block] = 'reason_unrecorded'
        written += 1
    return written


def field_state(has_value, absent_state):
    """One of present, checked_absent, not_read_this_cycle, not_probed or missing for one block on one row.

    A counter that adds "no source can ever state this" to "we read the page and did
    not fill it" stops meaning "we have a defect" and starts meaning "some rows are what they are", and then
    everyone learns to ignore it. The three states are the split: present carries a value; checked_absent means
    the row itself states a source-grounded reason the field cannot be shown (probed_empty, no_source,
    no_meetings, insufficient_history) or that a value the last build published was not witnessed leaving
    (removed_unwitnessed); not_read_this_cycle means the fixture was read and this field's page was not read in
    this cycle; not_probed means no page was read for the fixture at all, so the block was never asked for;
    missing is everything else, a value this build threw away included. All four but `missing` are coverage
    statements; only `missing` is a defect count.

    2026-12-12 (parent): `not_read_this_cycle` sat inside `not_probed` until today, and the count that merged them
    was read as "no page was read for these fixtures". On the served index at 12:26:50Z, 211 of the 234 referee
    rows in that column were the other fact: the fixture was read and the referee's page was not. The screen
    already prints the two apart (`MatchDetailsBook.kt`: "الصفحة ما اتقريتش" against "ما اتقريتش الدورة دي"), so the
    counter was the only place that merged them. The rest of `READ_ACT_TOKENS` - a read that failed, a budget that
    ran out, a fixture the centre does not carry - stays `not_probed`: in those the field's page was never asked
    for, which is what that word says.

    2026-12-11 (parent), for the next reader: a block total that holds while its parts move is the normal case -
    `venue` read 970/21/72 on the 09:07Z build and 973/20/70 on the 10:28Z one, with the sum at 1,063 both times,
    because the rows' content changed between the two. A total that holds while its parts move in the WRONG direction
    is the alarm, and that is the one worth chasing.
    """
    if has_value:
        return 'present'
    # The reason is written as a state, or as a state and a sentence explaining it
    # (`insufficient_history: the centre holds no finished match before this one`). Comparing the whole
    # string read the sentence as an unknown word and counted 41 form rows, 460 h2h rows and 379 table rows
    # as `missing` while each of them carried the reason in its own text. The state is the token before the
    # colon; a bare sentence with no token is still not a state and still counts as missing.
    token = str(absent_state or '').strip().split(':')[0].strip()
    # A reason may carry its own parenthesis before the colon - `read_failed (365, TimeoutError: The read operation
    # timed out): the game for this fixture could not be read` - and the token then came out as
    # `read_failed (365, TimeoutError`, which is no token at all. Measured on the served index at
    # 2026-12-12T00:48:28Z: one referee cell counted `missing` for a read that timed out, and `missing` is the only
    # one of the four states that reads as a defect of ours. The parenthesis belongs to the explanation, never to the
    # word, so the word is everything before it.
    if ' (' in token:
        token = token.split(' (')[0].strip()
    if token == 'not_probed':
        return 'not_probed'
    if token == 'not_read_this_cycle':
        # Its own word: not `checked_absent`, which says the source was asked and said no, and not `not_probed`,
        # which says no page was read for the fixture - both false on a row that carries `probed: true`. This is
        # the third fact, the fixture was read and this field's page was not, in this cycle.
        return 'not_read_this_cycle'
    if token in READ_ACT_TOKENS:
        # A reason that describes the reading is not the source's answer: `not_read_this_cycle` means this field's
        # page was not read, `removed_unwitnessed` means we lost sight of a value, `source_unreachable` means the
        # read did not come back. Filing any of them as `checked_absent` told a reader the source had been asked
        # and said no - 554 rows on the served index at 2026-12-11T07:55:41Z, 218 of them `referee`, a field the
        # owner asked for by name. The reason itself is still written in `absent`, so nothing is lost by saying
        # the honest word here: the block was never asked for.
        return 'not_probed'
    if token in LOSS_TOKENS:
        # A value the last build published and this one did not see leave. Not a defect - the row still says what it
        # lost - and not the source's answer either. It has its own family and its own bucket (`lost`); as a state
        # word it is `checked_absent`, because the row states its own reason.
        return 'checked_absent'
    # One list. `CHECKED_ABSENT_REASONS` was a second vocabulary for the same fact and is gone: it accepted
    # `goals_missing` but not `goals_published_in_centre`, `scored_match_without_goal_list` or
    # `goals_fewer_than_score`, so twelve rows carrying a written source reason counted as `missing` for a day.
    #
    # The history is worth keeping, because it is the day's pattern in one place. On 2026-12-10T11:22Z those rows
    # stopped the publish with `REFUSED write: coverage lost without a written reason {"goals": ...}`. The fix went
    # into the guard (`coverage_lost`), which now accepts any row that says why whatever state word it used, and
    # the test written beside it names the tokens. The rows were let through and the state was never corrected: the
    # alarm was repaired, the cause stayed, and the cause became invisible because the alarm stopped ringing.
    # `goals` has been the only field in the coverage table with a non-zero `missing` ever since.
    if token in SOURCE_ANSWER_TOKENS:
        return 'checked_absent'
    return 'missing'


def source_read(name, key, url, read_at, had):
    """One source this build read for a field, and whether that source carried the field."""
    return {'source': name, 'key': key or None, 'url': url or None,
            'read_at_utc': read_at or None, 'had': bool(had)}


def count_probed_unread(doc, row_probed):
    """How many cells on a probed row say `not_probed`, and which fields.

    The rule has to be enforced by the builder, not only by a test in a test
    file - a test proves a function, a guard proves every row the build produces. The builder refuses the write
    when a row it built this cycle carries one, so the path that wrote it wrong gets fixed instead of masked.
    """
    if not row_probed:
        return 0, []
    bad = sorted(f for f, why in (doc.get('absent') or {}).items() if why == 'not_probed')
    return len(bad), bad


def reconcile_probed_reasons(doc, row_probed):
    """Stop a row that says a page was read for it from saying, on a field, that none was.

    The contradiction was produced by three different paths - the field loop's
    `absent_reason`, `h2h_absent_reason`, and a reason carried from the previous index on a row this cycle did
    not read. Fixing one path left the other two: on the landed chain 223 cells on `probed: true` rows still say
    `not_probed` (h2h 149, venue.city 16, goals 21, round 21, stats 11, venue 4, referee 1). This runs once, on
    the assembled document, so every path goes through it, and returns how many cells it changed so the build can
    print the number instead of the next audit re-deriving it.
    """
    if not row_probed:
        return 0
    fixed = 0
    for f, why in list((doc.get('absent') or {}).items()):
        if why == 'not_probed':
            doc['absent'][f] = 'not_read_this_cycle'
            fixed += 1
    return fixed


# The vocabulary is a list of fields the index can **name**, not a list of fields that are **filled**. Two people
# read it the other way on 2026-12-11 and both times it cost a measurement: a field absent from this tuple is a
# column the screen can only report as zero, with no way to say "not published, and here is why". `team_rating` is
# the case in point - present 0 on every row, and it stays here because the reason it is never filled
# (`not_permitted_source`) has to reach the screen as a reason rather than as an empty block or a zero.
# 2026-12-11 (parent): team_rating is not here. Its only source is a page the owner excludes, so it can never be
# filled, and a field in this list says "this block is part of the picture" - which for a block that can never exist
# is a lie told once per document. The row still says why the block is absent (`absent.team_rating`); it is simply not
# counted as a block the document could carry.
COVERAGE_FIELDS = ('venue', 'referee', 'round', 'coaches', 'form', 'h2h', 'stats', 'goals',
                   'teams', 'players', 'table_full')


def reclassify_dropped_fields(row):
    """Give every dropped field a recognised state token and the sentence that explains it.

    Every row the index serves - rebuilt, carried forward from an earlier cycle, or
    stopped - has to account for every field it stopped publishing, with a state that is not an unknown one and a
    sentence saying why. A carried row kept the state it was written with and none of the prose, so a correction
    made two cycles ago read as a loss today. This is the last place every row passes through, so the invariant is
    enforced here rather than in each of the three paths that build a row.

    The state used to be written as the sentence itself, and the classifier only
    reads tokens, so a row that said exactly why a field was gone was counted `missing` - "nothing states why".
    Measured on the served index at 11:32Z: 7 rows (players 4, coaches 3) counted `missing` while the per-match
    file for the same build said `checked_absent`. The token for this fact already exists - `not_read_this_cycle`,
    which `field_state` counts as `not_probed` since the read acts were separated from the source's answers - and
    the sentence moves to `absent_reason`, where a reader still gets it. What it does not say is `checked_absent`:
    a field this cycle read no source for was not asked for, and `not_probed` is the honest word for it.
    """
    if not isinstance(row, dict):
        return 0
    absent = row.get('absent') if isinstance(row.get('absent'), dict) else {}
    fields = (row.get('dropped') or {}).get('fields') if isinstance(row.get('dropped'), dict) else row.get('dropped')
    if isinstance(fields, str):
        fields = [fields]
    fixed = 0
    for f in (fields or []):
        state = str(absent.get(f) or '').strip()
        if not state or state in UNKNOWN_STATES:
            state = 'not_read_this_cycle'
            absent[f] = state
            fixed += 1
        if ' ' in state and len(state) > 40:
            continue  # the state is itself the sentence
        why = DROP_STATE_REASONS.get(state) or (
            'the previous build published this field and this build has no source that states it (%s)' % state)
        row.setdefault('absent_reason', {})[f] = why
    return fixed


def coverage_from_has(has, absent=None, sources=None, not_read=None):
    """The four states for every block, from a row's own has map and absent map.

    The index row and the match document each carried their own copy of this loop, and
    the copy a test could reach (`field_coverage`, on the document) was not the one the index published from.
    There is one computation now, fed by whichever map the caller holds: `field_coverage` passes the document,
    whose fields are its has map, and the index passes the `has` map it publishes. Measured on the served files
    before the change: `has[f] == bool(doc[f])` on 477 rows x 8 fields, no disagreement, so both callers ask the
    same question. The absent map is a different matter and deliberately not unified here: the index reclassifies
    the reasons it carries (see the loop in main()), so the two callers do not always read the same one, and
    tests/test_build_match_details_feed.py records that divergence rather than papering over it.
    """
    absent = absent if isinstance(absent, dict) else {}
    out = {}
    for fname in COVERAGE_FIELDS:
        state = field_state(field_present(fname, has), absent.get(fname))
        entry = {'state': state}
        if state != 'present' and fname in ('venue', 'referee'):
            entry['sources'] = list((sources or {}).get(fname) or [])
            entry['not_read'] = list((not_read or {}).get(fname) or [])
            entry['reason'] = absent.get(fname)
        out[fname] = entry
    return out


def field_coverage(doc, sources=None, not_read=None):
    """The three states for every block on one row, with the sources read for the two fields the gate counts.

    The per-source list is written only where the field is not present, and only for venue and referee: those are
    the two counters the gate measures as missing, and a per-source list on all eight blocks would triple every
    match file to restate what `provenance` already says about the blocks that carry a value. The states
    themselves come from `coverage_from_has`, which the index uses too.
    """
    return coverage_from_has(doc, (doc or {}).get('absent'), sources, not_read)


def rebuild_table_full(index_rows, docs, standings_doc, ties, names):
    """A carried row whose competition table we hold gets the table, not a note about the index.

    Measured on the served index at 2026-12-11T07:16:18Z: 257 rows carried no `table_full` and no reason at all.
    Running this lane's own resolver over them - `standings_sides` then `table_full_from_standings`, the same two
    calls the build makes for a row it rebuilds - says 149 of them would carry a table today: the competition is
    in `competition_standings.json` and both clubs are in its rows. Those 149 were never missing data; they were
    rows nobody rebuilt. The other 108 get the reason the resolver states - 67 `team_not_in_the_table`,
    33 `no_standings_for_competition`, 8 `source_unreachable` - and that reason is evidence, because a path
    tried and failed rather than a backfill reading a `has` map.

    A row whose document has no club block is left to the caller: a table lives under a side of `teams`, and
    `backfill_block_reasons` carries that block's own reason instead. Nothing a row already publishes is
    replaced, and a row that already carries the block is not touched.
    """
    filled, reasoned, skipped = [], [], 0
    for mk, row in (index_rows or {}).items():
        if not isinstance(row, dict):
            continue
        doc = (docs or {}).get(mk)
        if not isinstance(doc, dict):
            doc = published_doc(mk)
        if not isinstance(doc, dict):
            continue
        # The document decides, not the `has` map: before this cycle's reconcile no row carried
        # `has.table_full` at all, so a guard on `has` would have rebuilt 1,063 rows - and rewritten a reason
        # over 616 documents that already carry the block. A row that has the table is not a row to rebuild.
        if field_present('table_full', doc):
            continue
        teams = doc.get('teams')
        if not isinstance(teams, dict) or not teams:
            skipped += 1
            continue
        rec = {'competition_ar': row.get('competition_ar'), 'home_ar': row.get('home_ar'),
               'away_ar': row.get('away_ar'), 'match_key': mk}
        block, why = standings_sides(rec, standings_doc, ties, names)
        table, table_why = table_full_from_standings(block, why)
        absent = row.get('absent')
        if not isinstance(absent, dict):
            absent = {}
            row['absent'] = absent
        if table:
            for side, side_block in table.items():
                team = teams.get(side)
                if not isinstance(team, dict):
                    continue
                team['table_full'] = side_block
                team.setdefault('provenance', {})['table_full'] = pv('competition_standings', None, None,
                                                                     computed=True)
            row.setdefault('has', {})['table_full'] = True
            absent.pop('table_full', None)
            doc_absent = doc.get('absent')
            if isinstance(doc_absent, dict):
                doc_absent.pop('table_full', None)
            filled.append(mk)
        else:
            absent['table_full'] = table_why
            doc.setdefault('absent', {})['table_full'] = table_why
            reasoned.append(mk)
    return filled, reasoned, skipped


def reconcile_has_with_documents(index_rows, docs):
    """`has` is what the index tells the screen; it may not disagree with the file it describes.

    Measured on the served index at 2026-12-11T07:16:18Z: `coverage_counts.table_full` was present 242 ·
    checked_absent 196 · not_probed 21 · missing 604, while **616 served documents carried
    `teams.<side>.table_full` with real numbers** (position, points, played). 607 of those rows were stopped
    rows, and a stopped row's `has` is copied from the saved row - `block_has_value(f, kept.get(f))` - which
    describes the row at the time it was written, not the document now. A `has` that says empty about a block
    the file carries costs the screen the block, which is the same loss as a field that says a value is there
    when it is not, pointing the other way.

    The document is the authority, and `field_present` is the one function that knows where `table_full`
    lives (under each side of `teams`). Only a row with a document on disk is touched: a carried row with no
    file keeps the answer it was published with, because there is nothing newer to ask.
    """
    fixed = []
    for mk, row in (index_rows or {}).items():
        doc = (docs or {}).get(mk)
        if not isinstance(row, dict) or not isinstance(doc, dict):
            continue
        has = row.setdefault('has', {})
        served = bool(field_present('table_full', doc))
        if bool(has.get('table_full')) != served:
            has['table_full'] = served
            fixed.append(mk)
    return fixed


def backfill_block_reasons(index_rows, docs):
    """A row that does not publish a block says why, even on a cycle that did not rebuild it.

    Measured on the served index at 2026-12-11T07:16:18Z: `coverage_counts.team_rating` was present 0 ·
    checked_absent 785 · not_probed 21 · missing 257. The 785 carried the sentence; the 257 were rows written
    before the sentence existed in the build path and carried forward untouched, so a reader of those documents
    was told nothing at all. A carried row is not a rebuilt row, and a reason about the source does not expire
    because this cycle did not re-ask the question: the block's only source is excluded either way.

    Only the reason is written. No value is added, nothing the row already says is replaced, and a row that
    states its own reason keeps it.
    """
    filled = []
    for mk, row in (index_rows or {}).items():
        if not isinstance(row, dict):
            continue
        if (row.get('has') or {}).get('team_rating'):
            continue
        absent = row.get('absent')
        if not isinstance(absent, dict):
            absent = {}
            row['absent'] = absent
        if absent.get('team_rating'):
            continue
        absent['team_rating'] = TEAM_RATING_ABSENT
        doc = (docs or {}).get(mk)
        if isinstance(doc, dict):
            d_absent = doc.get('absent')
            if not isinstance(d_absent, dict):
                d_absent = {}
                doc['absent'] = d_absent
            if not d_absent.get('team_rating'):
                d_absent['team_rating'] = TEAM_RATING_ABSENT
        filled.append(mk)
    # `table_full` lives under the two sides of `teams`. A row whose teams block is absent cannot carry a table,
    # and the reason it cannot is the reason the block is absent - one fact, one level up. Measured on the served
    # index at 2026-12-11T07:16:18Z: 15 rows, all written 2026-12-09T22:57, all with an empty `teams` and
    # `absent.teams` stating `not_probed` (13) or `no_source` (2), and none of them saying anything about the
    # table. The reason is copied, never invented: a row whose block is absent with no stated reason stays as
    # it is, and so does a row that states its own.
    for mk, row in (index_rows or {}).items():
        if not isinstance(row, dict) or (row.get('has') or {}).get('table_full'):
            continue
        absent = row.get('absent') if isinstance(row.get('absent'), dict) else {}
        if absent.get('table_full'):
            continue
        doc = (docs or {}).get(mk)
        if not isinstance(doc, dict):
            doc = published_doc(mk)
        if not isinstance(doc, dict):
            continue
        teams = doc.get('teams')
        if isinstance(teams, dict) and teams:
            continue
        teams_why = (doc.get('absent') or {}).get('teams')
        if not str(teams_why or '').strip():
            continue
        absent['table_full'] = teams_why
        doc.setdefault('absent', {})['table_full'] = teams_why
        filled.append(mk)
    return filled


def coverage_states(coverage):
    """The compact form of the coverage block that goes in the index: field -> one word."""
    return {f: (e or {}).get('state') for f, e in (coverage or {}).items()}


def coach_photo_only_rows(index_rows, docs):
    """Turn every row that serves a coaches block carrying a photograph and no name into a checked absence.

    Runs over the rows as they will be served - rebuilt this cycle, stopped, or carried from the previous file -
    because a carried row publishes the earlier cycle's document, and that document can carry the same
    photograph-only block. A row whose coaches block is non-empty was counted as serving a coach; here it counts
    only when the block names one. The row's own absent map is where it already says why a field it does not serve
    is missing, so the reason goes there and the coverage state becomes checked_absent rather than a lost fact.
    """
    fixed = 0
    for mk, row in (index_rows or {}).items():
        if not isinstance(row, dict):
            continue
        doc = (docs or {}).get(mk)
        if not isinstance(doc, dict):
            doc = published_doc(mk)
        if not isinstance(doc, dict) or not state_coach_photo_only(doc):
            continue
        row.setdefault('has', {})['coaches'] = False
        if isinstance(row.get('coverage'), dict):
            row['coverage']['coaches'] = 'checked_absent'
        row.setdefault('absent', {}).setdefault('coaches', 'photo_without_a_name')
        fixed += 1
    return fixed


# 2026-12-11 (parent): the published counter covered 8 of the 12 fields this file computes, so a row could go
# missing on `teams`, `players`, `table_full` or `team_rating` and the summary said nothing about it. A counter
# that reports on work it never looked at is worse than no counter, because the number gets quoted. It counts
# the whole vocabulary now. The loss guard below stays on the eight it judged before: its per-row explanation
# reads a `has` map that does not carry the two team fields the same way, so widening the gate in the same
# change would refuse writes for a drop nothing can explain yet. Widening the summary is a measurement;
# widening the refusal is a decision with its own measurement behind it.
COVERAGE_GATED_FIELDS = ('venue', 'referee', 'round', 'coaches', 'form', 'h2h', 'stats', 'goals')


def fields_coverage(counts, total, verified=None):
    """One table: how far each block reaches, as present / total / pct, with the four states beside it.

    2026-12-11 (parent 18:13): the index carried `coverage_counts` - four numbers per field and no denominator - so
    the only way to answer "what share of the matches has form" was to divide by a total the file does not state.
    The share is the number a person acts on (a block that prints empty in 91% of matches is worse than no block),
    and a share without its denominator is a number nobody can check, so both are written.
    """
    verified = verified or {}
    out = {}
    for field in sorted((counts or {})):
        c = counts[field] or {}
        present = int(c.get('present') or 0)
        held = verified.get(field)
        # Both words are "nobody looked": `not_read_this_cycle` (the fixture was read, this field's page was not)
        # and `not_probed` (no page was read for the fixture at all). `not_read` is the total a reader takes for the
        # gap; the two are published beside it so the gap is never one number again.
        not_read_this_cycle = int(c.get('not_read_this_cycle') or 0)
        not_probed = int(c.get('not_probed') or 0)
        not_read = not_read_this_cycle + not_probed
        out[field] = {
            # `claimed` is what the row's own has map says; `verified` is what the document that ships actually
            # holds. They are two numbers under two names because one number that mixes them is how a row that
            # claims a block it does not carry reads as coverage.
            'present': present,
            'claimed': present,
            'verified': held,
            # `not_read` is "nobody looked" and `no_block` is "a source was read and has no block". They were both
            # arriving as an absence with no name, and on 2026-12-11 87 rows took the not_read_this_cycle token -
            # if the two wear the same name on screen, the same mistake is made twice in a new shape.
            'not_read': not_read,
            'no_block': int(c.get('checked_absent') or 0),
            'total': total,
            'rows_looked_at': total,
            'pct': round(100.0 * present / total, 1) if total else 0.0,
            'verified_pct': (round(100.0 * held / total, 1) if (held is not None and total) else None),
            'checked_absent': int(c.get('checked_absent') or 0),
            'not_read_this_cycle': not_read_this_cycle,
            'not_probed': not_probed,
            'missing': int(c.get('missing') or 0),
        }
    return out


def document_has(field, doc):
    """Whether the document that ships actually holds this block, read from where the block really lives.

    `block_has_value` answers the question for a field's own value; three of these blocks do not sit at the top
    level of the document, and asking the top level answered "no" for all of them: `players` is
    `players.<side>.stars[]` (the shape a guard in this tree read as a list and so never reached a row), and
    `table_full` is `teams.<side>.table_full`. A claim checked against the wrong place is how 94 rows said they had
    a form block and did not, and it is also how a re-derivation can break 763 rows that are fine.
    """
    if not isinstance(doc, dict):
        return False
    if field == 'players':
        return any(((doc.get('players') or {}).get(side) or {}).get('stars') for side in ('home', 'away'))
    if field == 'table_full':
        teams = doc.get('teams') or {}
        return any(isinstance((teams.get(side) or {}).get('table_full'), dict) for side in ('home', 'away'))
    return block_has_value(field, doc.get(field))


def has_document_mismatches(index_rows, docs):
    """Every row whose `has` map disagrees with the document that ships, by field.

    2026-12-11 (parent 18:15): 94 rows said `has.form = true` while the document carried no form and said why
    (`source_not_permitted`). The claim was derived once and then carried, and nothing re-derived it, so the index
    reported coverage the documents did not have. `has` is the row's claim about its own document; a claim nobody
    re-checks against the document is the defect this counts, whatever wrote it.
    """
    out = {'count': 0, 'by_field': {}, 'first': []}
    for mk, row in (index_rows or {}).items():
        doc = (docs or {}).get(mk)
        if not isinstance(doc, dict):
            continue
        has = row.get('has') if isinstance(row.get('has'), dict) else {}
        for field in HAS_FIELDS:
            claimed = bool(has.get(field))
            held = document_has(field, doc)
            if claimed == held:
                continue
            out['count'] += 1
            out['by_field'][field] = out['by_field'].get(field, 0) + 1
            if len(out['first']) < 8:
                out['first'].append({'match_key': mk, 'field': field, 'claimed': claimed, 'document': held})
    return out


def details_reachability(index_rows, centre_keys, details_dir=None):
    """Every file in match_details/, and whether a centre key reaches it.

    2026-12-11 (parent): 1,454 files in match_details/, and 648 of them carry a key match_center does not have - so
    the app, which opens a match from the centre, cannot reach them at all. They are not old history: 647 of the 648
    are inside the centre's own date range. Two different things wear the same number, and the plan differs for each:

    - `rekey`: the same fixture (same date, same two teams) is in the centre under a different key, so the file needs
      moving to that key with `rekeyed_from` recorded. A move that is written down, not a file that is forgotten.
    - `out_of_scope`: no centre fixture matches it at all. The centre carries 34 competitions by rule, and a fixture
      outside them is absent on purpose - not a defect, and not something to rekey into a row that should not exist.

    `unexplained` is the number that matters: a file that is neither reachable, nor a rekey, nor out of scope.
    """
    if details_dir is None:
        details_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                   'match_details')
    centre_keys = set(centre_keys or ())
    by_date = {}
    for mk, row in (index_rows or {}).items():
        if mk in centre_keys:
            by_date.setdefault(mk.split('|')[0], []).append((mk, row))
    # every centre key has to be reachable even when the index carries no row for it yet
    by_date_keys = {}
    for mk in centre_keys:
        by_date_keys.setdefault(mk.split('|')[0], set()).add(mk)

    files = reachable = rekey = out_of_scope = unexplained = 0
    examples = []
    try:
        names = sorted(os.listdir(details_dir))
    except OSError:
        names = []
    for name in names:
        if not name.endswith('.json') or name == 'index.json':
            continue
        files += 1
        try:
            with open(os.path.join(details_dir, name), encoding='utf-8') as fh:
                doc = json.load(fh)
        except (OSError, ValueError):
            unexplained += 1
            continue
        mk = doc.get('match_key') or ''
        if mk in centre_keys:
            reachable += 1
            continue
        date = mk.split('|')[0]
        home = str(doc.get('home_ar') or '').strip()
        away = str(doc.get('away_ar') or '').strip()
        same = [(ck, c) for ck, c in by_date.get(date, [])
                if str(c.get('home_ar') or '').strip() == home and str(c.get('away_ar') or '').strip() == away]
        if same:
            rekey += 1
            if len(examples) < 6:
                examples.append({'file': name, 'from': mk, 'to': same[0][0]})
        elif by_date_keys.get(date):
            out_of_scope += 1
        else:
            out_of_scope += 1
    return {'details_files': files, 'reachable': reachable, 'rekey': rekey, 'out_of_scope': out_of_scope,
            'unexplained': unexplained, 'rows_looked_at': files, 'rekey_examples': examples,
            'counts': 'a file whose key the centre does not carry cannot be opened from the app; rekey is the same '
                      'fixture under another key (needs moving, with rekeyed_from recorded), out_of_scope is a '
                      'fixture the centre does not carry by rule, and unexplained is the number to drive to zero'}


def lineup_keys(lineup_dir=None):
    """The fixture keys that have a lineup file, the keys whose file states a starter, and the file count.

    Owner 2026-12-13 (parent): a file existing is not a lineup. Measured on the 806 served documents that day:
    275 finished matches carried no lineup and no reason, and every one of their lineup files exists with zero
    rows on both sides - so the index said `has.lineups: true` about a block the document does not have, and the
    reader was told nothing. The second set is the one `has` may be read from.
    """
    if lineup_dir is None:
        lineup_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'lineups')
    keys, with_rows, files = set(), set(), 0
    try:
        names = sorted(os.listdir(lineup_dir))
    except OSError:
        names = []
    for name in names:
        if not name.endswith('.json'):
            continue
        files += 1
        try:
            with open(os.path.join(lineup_dir, name), encoding='utf-8') as fh:
                doc = json.load(fh)
        except (OSError, ValueError):
            continue
        mk = doc.get('match_key') if isinstance(doc, dict) else None
        if not mk:
            continue
        keys.add(mk)
        if any(((doc.get(side) or {}).get('rows')) for side in ('home', 'away')):
            with_rows.add(mk)
    return keys, with_rows, files


def form_full_counts(docs):
    """How many documents carry five results for BOTH sides - the only form block a screen can fill.

    2026-12-11 (parent 18:17): the number to follow is not "the block exists" (780) but "the block can be drawn"
    (246 of 1,063). A block present with one side empty prints half a card, which is the same empty block from the
    reader's side.
    """
    both = one_empty = looked = 0
    for doc in (docs or {}).values():
        if not isinstance(doc, dict):
            continue
        looked += 1
        form = doc.get('form') or {}

        def _len(side):
            block = form.get(side)
            last = block.get('last5') if isinstance(block, dict) else None
            return len(last) if isinstance(last, list) else 0
        home, away = _len('home'), _len('away')
        if home >= 5 and away >= 5:
            both += 1
        if home == 0 or away == 0:
            one_empty += 1
    return {'form_full': both, 'one_side_empty': one_empty, 'rows_looked_at': looked,
            'counts': 'form_full is five results on both sides - the only form block a screen can fill; '
                      'one_side_empty is a block that would print half a card'}


def lineups_coverage(match_keys, lineup_dir=None):
    """The share of the index that has a lineup, matched on the fixture key the lineup files themselves carry.

    The lineups are their own tree (`lineups/<date>_<time>_<home>_<away>.json`, each naming its match_key), so
    nothing in the index could say what share of matches has a lineup without opening every document. Read once,
    here, and published as a number next to the others.

    A fixture with no lineup file is `not_probed`: nobody has read a lineup for it. That is not a source saying the
    lineup does not exist, and the two must not be counted as one.
    """
    if lineup_dir is None:
        lineup_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'lineups')
    have, files = set(), 0
    try:
        names = sorted(os.listdir(lineup_dir))
    except OSError:
        names = []
    for name in names:
        if not name.endswith('.json'):
            continue
        files += 1
        try:
            with open(os.path.join(lineup_dir, name), encoding='utf-8') as fh:
                mk = json.load(fh).get('match_key')
        except (OSError, ValueError):
            continue
        if mk:
            have.add(mk)
    keys = list(match_keys or [])
    present = sum(1 for mk in keys if mk in have)
    total = len(keys)
    return {'present': present, 'total': total,
            'pct': round(100.0 * present / total, 1) if total else 0.0,
            'lineup_files': files,
            'matched_on': 'match_key carried by the lineup file',
            'not_probed': total - present,
            'counts': 'a fixture with no lineup file has not been read for one; it is not a source saying there '
                      'is no lineup'}


def coverage_vs_has_mismatches(index_rows):
    """Every cell whose coverage word is not what the row's own has and absent maps say, rewritten to agree.

    The states are derived from those two maps, so a disagreement is not an opinion: the row publishes the block as
    present while its own map says it is not, or says nobody was asked while the map names a source that answered.
    Measured on the served index at 2026-12-12T12:26:50Z: 44 cells, 43 of them `players` published `present` beside
    `has.players: false` (example 2026-12-12|19:00|ys:101633|ys:102134) - the states were computed before the pass
    that re-reads the claim off the document. `players` is not one of the eight fields the gate counts, so no counter
    saw it.

    It rewrites rather than refuses. The truth is computable from the row, so there is nothing for a person to decide,
    and a refusal here would stop the 1,062 rows that are fine to report one that is not - the shape of the three
    publish stops this tree took on 2026-12-12 (referee 203 rows, broadcasters one row, and a NameError that took the
    whole file). The count is printed and published as `coverage_vs_has`, so the path that wrote the wrong cell is
    still chased, from a number instead of from a dead feed.
    """
    out = {'count': 0, 'corrected': 0, 'by_field': {}, 'examples': []}
    for mk, row in (index_rows or {}).items():
        if not isinstance(row, dict):
            continue
        cov = row.get('coverage')
        has = row.get('has') or {}
        absent = row.get('absent') or {}
        for field in COVERAGE_FIELDS:
            want = field_state(block_has_value(field, has.get(field)), absent.get(field))
            got = (cov or {}).get(field)
            if got == want:
                continue
            out['count'] += 1
            out['by_field'][field] = out['by_field'].get(field, 0) + 1
            if len(out['examples']) < 5:
                out['examples'].append('%s %s: published %s, the maps say %s' % (mk, field, got, want))
            if isinstance(cov, dict):
                cov[field] = want
                out['corrected'] += 1
    return out


def correct_has_from_the_document(index_rows, docs):
    """Read every row's has map off the document that ships, and the coverage states off that map.

    2026-12-11 (parent 18:15): `has` is the row's claim about the document, and on 94 rows the claim outlived the
    block - `has.form` was true while the document carried no form and said why (source_not_permitted). A claim
    derived once and then carried is a claim nobody re-checks, so it is derived here from the document that ships,
    on every row, after every path has had its say.

    2026-12-12 (parent): the states were computed from the claim before this pass corrected it, so a row whose claim
    outlived its block went on publishing `coverage.players: present` beside `has.players: false` - 43 cells on the
    served index at 12:26:50Z, every one of them a block the document does not carry. The states are read off the
    corrected map here, in the same pass, so the row cannot say the block is there and that it is not.
    """
    mismatches = has_document_mismatches(index_rows, docs)
    corrected = reasons_written = coverage_recomputed = 0
    for mk, row in (index_rows or {}).items():
        doc = (docs or {}).get(mk)
        if not isinstance(doc, dict):
            continue
        has = row.get('has') if isinstance(row.get('has'), dict) else {}
        changed = False
        for field in HAS_FIELDS:
            truth = document_has(field, doc)
            if bool(has.get(field)) == truth:
                continue
            # A row that claimed a block it does not carry, and says nothing about it, is the silent row this whole
            # tree refuses. Measured on the served index: 87 of the 304 disagreements (players 39, table_full 48) had
            # no reason anywhere - on the row or in the document. The token for "no source read it this cycle" is
            # the existing one, and the sentence is the one this file already writes for it.
            if not truth and not ((row.get('absent') or {}).get(field)):
                row.setdefault('absent', {})[field] = 'not_read_this_cycle'
                row.setdefault('absent_reason', {})[field] = DROP_STATE_REASONS.get(
                    'not_read_this_cycle', 'no source was read for this field this cycle')
                reasons_written += 1
            has[field] = truth
            corrected += 1
            changed = True
        row['has'] = has
        if changed:
            before = dict(row.get('coverage') or {})
            row['coverage'] = coverage_states(coverage_from_has(has, row.get('absent')))
            coverage_recomputed += sum(1 for f in before
                                       if before.get(f) != (row['coverage'] or {}).get(f))
    return {'mismatches': mismatches, 'corrected': corrected, 'reasons_written': reasons_written,
            'coverage_recomputed': coverage_recomputed}


def coverage_counts(index_rows):
    """The coverage states added up, per field, for every field in the vocabulary.

    A page nobody read is not a defect: counting `not_probed` inside `missing` made the defect number a
    statement about which fixtures have a readable page, and a number that moves for that reason stops being
    read. The two are counted side by side, and `missing` keeps only the rows nothing explains.

    2026-12-11 (parent): `coverage_counts` and `coverage_buckets` are two vocabularies for one fact, and the reader
    has to be told so, or the same field looks like two different numbers. Referee at the 10:28:23Z build read
    present 526 / checked_absent 284 / not_probed 253 / missing 0 in the counts, and present 526 / absent 257 /
    unknown 253 / lost 27 in the buckets. `checked_absent` is `absent` plus `lost`, `unknown` is `not_probed`;
    both sum to 1,063. Neither is wrong and neither may be reported against the other without saying which is which.

    2026-12-12 (parent): `not_read_this_cycle` left `not_probed` for a column of its own, so the five add up to the
    rows and `not_probed` means only what it says. Referee on the served index at 12:26:50Z: present 536 /
    checked_absent 293 / not_read_this_cycle 211 / not_probed 23 / missing 0, still 1,063.
    """
    out = {}
    for field in COVERAGE_FIELDS:
        counts = {'present': 0, 'checked_absent': 0, 'not_read_this_cycle': 0, 'not_probed': 0, 'missing': 0}
        for row in (index_rows or {}).values():
            state = ((row.get('coverage') or {}).get(field) or 'missing')
            counts[state] = counts.get(state, 0) + 1
        out[field] = counts
    return out


def reason_bucket(reason, where=''):
    """Which of the two honest buckets a written reason belongs to, or a loud failure naming the token.

    No default in either direction. A token that matches neither list is a fact this counter has never been taught,
    and a default would file it under a bucket nobody chose and let the sum go on looking correct.
    """
    token = str(reason or '').split(':')[0].strip()
    if not token:
        raise ValueError('%s: a checked absence with no reason cannot be bucketed' % (where or 'coverage'))
    if token in READ_ACT_TOKENS:
        return 'unknown'
    if token in LOSS_TOKENS:
        return 'lost'
    if token in SOURCE_ANSWER_TOKENS:
        return 'absent'
    raise ValueError('%s: reason token %r is in neither the read-act nor the source-answer list; add it to the '
                     'one it belongs to in this file rather than defaulting it' % (where or 'coverage', token))


def coverage_buckets(index_rows):
    """`present` / `absent` / `not_read_this_cycle` / `unknown` / `lost` per field, and the five add up.

    `present` is the row publishing the block. A `checked_absent` row is bucketed by the token it wrote: a source
    that answered "no" is `absent`, a read that never happened is `unknown`, and a value that was published by an
    earlier build and did not come back is `lost`. `not_read_this_cycle` has its own bucket since 2026-12-12: it
    used to be counted `unknown` beside `not_probed`, which made 211 referee rows on the served index look like rows
    nothing explained. `unknown` keeps `not_probed` (no page was read for the fixture at all) and `missing` (a row
    nothing explains), because those are the two we really do not know about.
    """
    out = {}
    for field in COVERAGE_FIELDS:
        buckets = {'present': 0, 'absent': 0, 'not_read_this_cycle': 0, 'unknown': 0, 'lost': 0}
        for mk, row in (index_rows or {}).items():
            state = ((row.get('coverage') or {}).get(field) or 'missing')
            if state == 'present':
                buckets['present'] += 1
            elif state == 'checked_absent':
                buckets[reason_bucket((row.get('absent') or {}).get(field), '%s %s' % (mk, field))] += 1
            elif state == 'not_read_this_cycle':
                buckets['not_read_this_cycle'] += 1
            else:
                buckets['unknown'] += 1
        out[field] = buckets
    return out


def unread_reason_counts(index_rows):
    """The unread rows by the reason the reader recorded, and the rows that carry no measurement.

    `reason_not_recorded` is not a reason the reader gave: it is the token a row carries when the record the code
    would be read from was written before the reader recorded that field. Counting it beside the reasons made the
    split read as if the reader had looked and said "no reason", and 55 of 134 rows went unmeasured while the
    total looked complete. It is returned on its own, to be published beside the reasons rather than inside them.
    """
    reasons, unmeasured = {}, 0
    for row in (index_rows or {}).values():
        code = row.get('no_read_reason_code')
        if code == 'reason_not_recorded':
            unmeasured += 1
            continue
        if code:
            reasons[code] = reasons.get(code, 0) + 1
    return reasons, unmeasured


def coverage_read_act_reasons(index_rows, cov_counts):
    """What the two not-read columns are made of, per field, in the row's own words.

    `not_probed` collects every reason that describes the reading - the page was not read this cycle, the read did
    not come back, the budget ran out - so a field can report 171 there while nine of those rows are a gap of ours
    the source counts and we could not read (`not_read`). Measured on the served index at 2026-12-11T09:07:36Z:
    h2h `not_probed` was 171 rows and nothing in the file said which of them were read acts and which were ours,
    because `coverage_absent_reasons` only sums `checked_absent` and `coverage_missing_reasons` only sums
    `missing`. The token is still written on every row; this makes it countable, which is the difference between
    a reason that exists and a reason a reader can see.
    """
    fields = list(cov_counts or {})
    for row in (index_rows or {}).values():
        for field in (row.get('coverage') or {}):
            if field not in fields:
                fields.append(field)
    read_acts = {}
    for field in fields:
        bucket = {}
        for row in (index_rows or {}).values():
            if ((row.get('coverage') or {}).get(field) or '') not in ('not_probed', 'not_read_this_cycle'):
                continue
            why = str((row.get('absent') or {}).get(field) or 'no written reason')
            bucket[why] = bucket.get(why, 0) + 1
        read_acts[field] = bucket
    return read_acts


def coverage_reason_maps(index_rows, cov_counts):
    """Why every field that reports a coverage state is in the state it is in, for every field.

    Only venue, referee and stats summed their reasons, so 142 rows reported
    `missing` for round, coaches, form, h2h, goals, teams and players with no entry under
    `coverage_missing_reasons` at all. A `missing` count with no reason reads as unexplained loss, and the
    project rule is that a row with no written reason is a defect of ours rather than missing data. The reason a
    row already carries in `absent` is now summed for every field the row reports coverage for, teams and players
    included, and a row that truly has none says `no written reason` so the defect stays visible instead of
    disappearing into a field the summary never looked at.
    """
    fields = list(cov_counts or {})
    for field in ('teams', 'players'):
        if field not in fields:
            fields.append(field)
    for row in (index_rows or {}).values():
        for field in (row.get('coverage') or {}):
            if field not in fields:
                fields.append(field)
    reasons, missing = {}, {}
    for field in fields:
        absent_map, missing_map = {}, {}
        for row in (index_rows or {}).values():
            state = ((row.get('coverage') or {}).get(field) or 'missing')
            why = str((row.get('absent') or {}).get(field) or 'no written reason')
            if state == 'checked_absent':
                absent_map[why] = absent_map.get(why, 0) + 1
            elif state == 'missing':
                missing_map[why] = missing_map.get(why, 0) + 1
        reasons[field] = absent_map
        missing[field] = missing_map
    return reasons, missing


def an_index_row_takes_the_reason_its_document_states(index_rows):
    """A row that states no reason for a block takes the one its own document states.

    The index row holds a copy of `absent` taken when the row was built, and the only pass that carries a reason
    from a document to a row runs inside the funnel - so a document this build did not rebuild keeps its stated
    reason on disk while its index row says nothing, and `coverage_missing_reasons` counts it as
    "no written reason", which the project reads as a defect of ours. Measured on the 09:11Z index: 118 referee
    blocks counted `missing` with no written reason, and 89 of them stated one in their own document (`not_published`
    on 86, the Latin-only sentence on 3). This reads each row's own document and fills only a field the row leaves
    blank: a row that states its own reason keeps it, and a document that states nothing leaves the row saying
    "no written reason", so the defect stays visible instead of being papered over.
    """
    taken = 0
    for row in (index_rows or {}).values():
        if not isinstance(row, dict):
            continue
        coverage = row.get('coverage') or {}
        if not coverage:
            continue
        absent = row.get('absent')
        if not isinstance(absent, dict):
            absent = row['absent'] = {}
        need = [f for f in coverage
                if coverage.get(f) != 'present' and not str(absent.get(f) or '').strip()]
        if not need:
            continue
        path = row.get('file')
        if not path or not os.path.exists(path):
            continue
        try:
            with open(path, encoding='utf-8') as f:
                doc = json.load(f)
        except (OSError, ValueError):
            continue
        stated = doc.get('absent') if isinstance(doc, dict) else None
        if not isinstance(stated, dict):
            continue
        for field in need:
            why = str(stated.get(field) or '').strip()
            if why:
                absent[field] = why
                taken += 1
    return taken


def refresh_the_coverage_reasons(index, index_rows, cov_counts):
    """The reason maps are built from the rows before the funnel; this is the same sum, after it.

    Several passes state a reason inside the funnel (the referee block pass, the carried-row pass, the funnel's own
    copy onto the index row), so a map summed before the funnel describes rows that are no longer the ones this file
    writes. Measured 2026-12-15: the summary was computed at line 11885 and the funnel ran at 12400, so every reason
    the funnel stated was missing from the count a reader sees. Recomputed here from the rows about to be published.
    """
    reasons, missing = coverage_reason_maps(index_rows, cov_counts)
    index['coverage_absent_reasons'] = reasons
    index['coverage_missing_reasons'] = missing
    index['coverage_read_act_reasons'] = coverage_read_act_reasons(index_rows, cov_counts)
    return index


SCOPE_DROPPED = os.path.join('data', 'scope_dropped.json')


def scope_dropped_keys(path=None):
    """The match keys the centre already removed for being outside the user's 34 followed competitions.

    `data/scope_dropped.json` is the centre's own record: every row it deleted says its competition and its reason.
    Measured on 2026-12-12 at `d15347d8f`: 401 rows there, and **all 257** index rows with no centre row are among
    them - so the decision was taken in the centre and the details tree simply never read the record.
    """
    try:
        doc = load(path or SCOPE_DROPPED) or {}
    except (IOError, OSError, ValueError):
        return set()
    return {str(r.get('match_key') or '') for r in (doc.get('rows') or [])
            if isinstance(r, dict) and r.get('match_key')}


def scope_dropped_reasons(path=None):
    """The reason the centre wrote beside each key it dropped out of scope, keyed by match key.

    The row leaves this file, so it cannot carry its own `absent[field]`: there is no row left to read it from. The
    reason is written here instead, in the index's own `out_of_scope` block, and handed to the coverage guard as a
    removal by a written rule - which is the third case `coverage_lost` already accounts for.
    """
    try:
        doc = load(path or SCOPE_DROPPED) or {}
    except (IOError, OSError, ValueError):
        return {}
    out = {}
    for r in (doc.get('rows') or []):
        if isinstance(r, dict) and r.get('match_key'):
            out[str(r['match_key'])] = {
                'competition_ar': r.get('competition_ar'),
                'reason': str(r.get('reason') or 'out_of_scope'),
                'at_utc': r.get('at_utc'),
            }
    return out


def drop_documents_out_of_scope(docs, index_rows, scope_keys, out_dir):
    """Remove the documents and index rows for fixtures the centre dropped out of scope, and nothing else.

    Owner 2026-12-12 (parent): a fixture the centre does not carry is never read again, so its document freezes -
    and one of them (`2026_11_30_16_00_ys_1925_ys_9752`, Goztepe x Trabzonspor) was publishing 0-1 from a read on
    2026-12-07 while the game states 2-0. A labelled row with a wrong score inside it is worse than no row: the
    screen reads the value, not the label. The row leaves with its file.

    **The guard is the list itself:** a key is removed only when it is in `scope_dropped.json`. The centre keeps a
    match of Al Ahly, Real Madrid or Manchester United even outside the 34 - that exception is applied before the
    drop, so those keys are not in this file and are never removed here.

    Returns the keys removed.
    """
    wanted = set(str(k) for k in (scope_keys or ()) if k)
    if not wanted:
        return []
    dropped = []
    for mk in list(docs or {}):
        if str(mk) not in wanted:
            continue
        docs.pop(mk, None)
        row = (index_rows or {}).pop(mk, None)
        name = os.path.basename(str((row or {}).get('file') or ''))
        if name:
            try:
                os.remove(os.path.join(out_dir, name))
            except OSError:
                pass
        dropped.append(mk)
    for mk in list(index_rows or {}):
        if str(mk) in wanted:
            index_rows.pop(mk, None)
            dropped.append(mk)
    return dropped


def files_the_index_does_not_name(out_dir, index_rows):
    """The match files on disk that no index row points at, as file names.

    A file is what the consumer fetches by path; a row is how it learns the file exists. A file with no row is a match
    nobody can reach from the index, and 391 of them were on the served tree on 2026-12-11: 286 are older files for a
    fixture the index carries under another key (the hash-keyed name from before the team ids were resolved), 1 is the
    file a rekeyed row points at under its old name, and 104 are fixtures that have left the centre. Counted by name,
    never by reading the file: the question is reachability, and reading 1400 documents to answer it is how a build
    turns a count into a cost.
    """
    named = {os.path.basename(str((r or {}).get('file') or '')) for r in (index_rows or {}).values()}
    named.discard('')
    try:
        on_disk = {n for n in os.listdir(out_dir) if n.endswith('.json') and n != 'index.json'}
    except OSError:
        return []
    return sorted(on_disk - named)


def classify_unnamed_files(out_dir, names, index_rows):
    """Split the match files no row names into the two things they are.

    A file with no row is one of two facts and the count has to say which. On the served tree at 2026-12-11 there were
    391: 286 are older files for a fixture the index carries under another key - the hash-keyed name from before the
    team ids were resolved - so the match is reachable and the file is a leftover; and 104 are fixtures that have left
    the centre, so nothing can reach them at all. One reason for both would be a counter that is wrong about 73% of
    what it counts, which is the defect this lane spent the night closing.
    """
    by_day = {}
    for row in (index_rows or {}).values():
        if not isinstance(row, dict):
            continue
        day = str(row.get('kickoff_utc') or '')[:10]
        if day:
            by_day.setdefault(day, set()).add((row.get('home_ar'), row.get('away_ar')))
    out = {'same_match_other_key': [], 'match_not_in_centre': []}
    for name in names or []:
        try:
            with open(os.path.join(out_dir, name), encoding='utf-8') as f:
                doc = json.load(f)
        except (OSError, ValueError):
            out['match_not_in_centre'].append(name)
            continue
        day = str(doc.get('kickoff_utc') or '')[:10]
        pair = (doc.get('home_ar'), doc.get('away_ar'))
        if day and pair in by_day.get(day, set()):
            out['same_match_other_key'].append(name)
        else:
            out['match_not_in_centre'].append(name)
    return out


def not_indexed_block(centre_rows, index_rows, held):
    """Every centre fixture the index does not carry, with the reason it is not there.

    The index is the file a consumer enumerates the population from, so a fixture
    that is in the centre and absent from `matches` has to be declared instead of left as a silence. The reason
    is a sentence and it is keyed by reason, so a second class of omission (a row the build dropped, say) can
    state something different instead of borrowing this one's words. A fixture already named in `held` is not
    repeated here: held carries its own reason.
    """
    indexed = set(index_rows or {})
    held_keys = set(held or {})
    reasons = {}
    for rec in sorted(centre_rows or [], key=lambda r: str(r.get('match_key'))):
        mk = rec.get('match_key')
        if not mk or mk in indexed or mk in held_keys:
            continue
        status = str(rec.get('status') or '')
        if status == 'postponed':
            why = 'the fixture is postponed and no new date has been announced'
        elif status == 'finished':
            why = 'the fixture is finished and no source page has been read for it'
        else:
            why = 'no source page has been read for this fixture'
        reasons.setdefault(why, []).append(mk)
    return {'count': sum(len(v) for v in reasons.values()), 'reasons': reasons}


NO_READ_REASONS = {
    'no_page_for_fixture':
        'the source publishes no page for this fixture: no page on its own day list names either club',
    'page_found_for_other_fixture':
        'a page was found for another fixture of one of the two clubs, and no page names both, so nothing read '
        'for this fixture is this match',
    'page_for_the_same_two_clubs':
        'a page names both clubs but states a different kickoff, so it is another meeting of the same two',
    'reason_not_recorded':
        'the read that failed for this fixture did not record why, so the reason is not known',
    'source_page_known_not_read':
        'the centre names a source page for this fixture, and no read of that page is in this build: the page '
        'exists, it has not been read, and that is not the same as the source publishing none',
    # Owner 2026-12-17 (parent): a row this run did not reach is not a row with no reason. The reading phase has a
    # budget now, and a run that stops reading at the ceiling publishes what it has - so the rows it never got to
    # say that, in the same vocabulary the screen already reads, instead of reason_not_recorded (which says the
    # reader failed and did not say why - a different fact).
    'not_read_this_cycle':
        'this build did not read this fixture: the reading phase reached its time budget first, and the next cycle '
        'reads it - nothing about the fixture itself is known to have failed',
}


def verified_ys_match_id(rec):
    """The ysscores match id the centre row itself proves for this fixture, or ''.

    The id comes from the row's own `kickoff_sources`: a listing read that named a match id and stated the same
    kickoff the row carries. Every such source has to agree on one id. A team id in the key (`ys:205687`) is a club,
    never a match, and a source that states another kickoff is another fixture, so neither is used.
    """
    want = (rec or {}).get('kickoff_utc')
    ids = set()
    for src in (rec or {}).get('kickoff_sources') or []:
        if not isinstance(src, dict) or src.get('kind') != 'listing_read':
            continue
        mid = str(src.get('match_id') or '')
        if not mid.isdigit():
            continue
        if not want or src.get('value_utc') != want:
            return ''
        ids.add(mid)
    return ids.pop() if len(ids) == 1 else ''


def verified_cached_ys_page(rec, page, mid):
    return bool(mid and rec.get('match_key') and page.get('for_match_key') == rec['match_key']
                and rec.get('kickoff_utc') and page.get('kickoff_utc_read') == rec['kickoff_utc']
                and page.get('read_at_utc') and url_names_match(str(page.get('read_url') or ''), mid, 'match'))


def ys_page_for_details(rec, pages, live_id=None):
    for mid in (str(live_id or ''), verified_ys_match_id(rec)):
        page = pages.get(mid) or {}
        if mid and page and (not page.get('for_match_key') or page['for_match_key'] == rec.get('match_key')):
            return mid, page
    mid = row_named_match_id(rec)
    page = pages.get(mid) or {}
    # The centre URL is a hint, not proof; never use a cached page for a retired key or another kickoff.
    if verified_cached_ys_page(rec, page, mid):
        return mid, page
    return str(live_id or '') or verified_ys_match_id(rec), {}


def note_ys_attendance_absence(doc, rec, page, mid):
    if (doc.get('attendance') is None and page.get('attendance_state') == 'not_published'
            and verified_cached_ys_page(rec, page, mid)):
        doc.setdefault('absent', {})['attendance'] = 'not_published'
        doc.setdefault('absent_reason', {})['attendance'] = 'The verified match page did not publish attendance.'
        doc.setdefault('absent_provenance', {})['attendance'] = pv(S_YS, page['read_url'], page['read_at_utc'])


def unread_reason_code(fg, rec=None):
    """Why nothing was read for this fixture, from the reader's own record.

    151 rows of the index said `not_probed` and nothing said why, so "the source
    has no page for this match" and "we could not match a page that exists" read the same on the screen. The
    reader now records, per candidate page, whether its slug named both clubs and why each page was refused;
    this turns that into one code per fixture. An entry written before the reader recorded it says
    `reason_not_recorded` rather than guessing a code it cannot support.
    """
    if isinstance(fg, dict) and fg.get('proved_page_not_read'):
        # A page is proved for this fixture and this build did not read it. The vocabulary already carries that
        # state, so the row says it instead of `reason_not_recorded`. The reason the page was not read - a source
        # the owner excludes, a read that failed - stays out of the sentence: the owner's rule is that a source is
        # not named beside the thing, and technical text about a source belongs in the broadcaster tab.
        return 'source_page_known_not_read'
    if not fg:
        # an empty record is no evidence the page is absent; a row that proves a page id has a page to read
        return 'source_page_known_not_read' if verified_ys_match_id(rec) else 'reason_not_recorded'
    if not fg.get('error'):
        return None
    if 'slug_both' not in fg:
        return 'reason_not_recorded'
    return 'page_for_the_same_two_clubs' if fg.get('slug_both') else 'page_found_for_other_fixture'


# One threshold for one meaning. The centre calls a referee, a commentator and a stadium value fresh for
# `VALUE_FRESH_HOURS` (24) in build_match_center.py; this build refused anything not read on the match's own calendar
# day, which is stricter than the file's own definition and refused a name five hours old because the clock had
# crossed midnight (Preston x Middlesbrough, read 2026-12-11T20:31:51Z, kickoff 2026-12-12T12:30Z). A referee is
# appointed before kickoff and a read inside this window is what the rest of the file already calls fresh.
LAYER_READ_FRESH_HOURS = 24


def layer_read_is_from_the_match_day(row, match_key):
    """Whether the lane's read of this page is fresh for the fixture it names.

    A referee is appointed hours before kickoff, and the lane's file is not re-read every cycle, so an old read can
    name a referee the appointment has replaced. The bound is the one the centre already uses for the same value
    (`VALUE_FRESH_HOURS = 24`), measured against the kickoff the match key states - not the calendar day, which
    refused a five-hour-old read for crossing midnight.
    """
    read = str((row or {}).get('fetched_at') or '')
    parts = str(match_key or '').split('|')
    if not read or len(parts) < 2:
        return False
    try:
        rt = calendar.timegm(time.strptime(read[:19], '%Y-%m-%dT%H:%M:%S'))
        ko = calendar.timegm(time.strptime(parts[0] + 'T' + parts[1] + ':00', '%Y-%m-%dT%H:%M:%S'))
    except (TypeError, ValueError):
        return False
    return abs(rt - ko) <= LAYER_READ_FRESH_HOURS * 3600


def fill_referee_from_the_live_layer(doc, row, match_key=None):
    """Write the referee the lane read onto a row this build read nothing for, and write nothing else.

    2026-12-11 (parent), so nobody reopens this looking for a code path: the referee number is a DATA limit now,
    not wiring. Measured on the served index at 10:28:23Z: 526 referee blocks present, 352 carrying an Arabic name.
    `channel_ys_layer.json` names 60 referees, 51 of those rows already publish a name, 9 do not, and 7 of the 9
    are refused because the page was read before the day of the match - so the layer can fill 2 rows today. The fix
    is opening those pages closer to kickoff, not another reader.

    A followed fixture nothing has been read for is in the index with every block absent `not_probed` and
    `probed` false, because this build did not open a page for it. The channel lane did open one, and that page
    names the referee. The field is published with the row's own url and read time; every other block keeps the
    state the unread row gave it, and the row still says it was not probed - one page read by another lane does
    not make the rest of the document read.
    """
    if not isinstance(doc, dict) or not layer_names_the_referee(row):
        return False
    if not row.get('url') or not row.get('fetched_at'):
        return False
    if isinstance(doc.get('referee'), dict) and doc['referee'].get('name_ar'):
        # it fills a gap and nothing else: a name this document already publishes was read from a page of its own,
        # and a second source replacing it would be one page overruling another with no evidence between them
        return False
    if not layer_read_is_from_the_match_day(row, match_key):
        # the page names the referee, but the read is older than the day of the match: the name is not published,
        # and the row says why instead of leaving the gap unexplained
        absent = doc.get('absent')
        if isinstance(absent, dict) and not doc.get('referee'):
            absent['referee'] = 'stale_read'
        return False
    doc['referee'] = {'name_ar': row['referee'],
                      'name_ar_source': 'source',
                      'name_ar_via': 'channel_ys_layer.json',
                      'provenance': {'name_ar': pv(S_YS, row.get('url'), row.get('fetched_at'))},
                      'sources': [{'source': S_YS, 'source_url': row.get('url'),
                                   'read_at_utc': row.get('fetched_at')}]}
    absent = doc.get('absent')
    if isinstance(absent, dict):
        absent.pop('referee', None)
        absent.pop('referee.name_ar', None)
    return True


def _carry_the_centres_kickoff_statement(rec, target):
    """Put the centre's own words about a missing kickoff on the row this build writes.

    A row with no clock has to say why, and the gate asks it in the centre's vocabulary: an `NA` in the time field
    is excused only when the row carries `kickoff_state: not_announced` and a `kickoff_reason_ar` beside it, because
    an NA with nothing written next to it is a deleted field and not a stated unknown. This index published neither
    name, so fourteen rows that state the unknown correctly - no kickoff, `kickoff_time_unknown: true`, the
    documented `date|NA|home|away` key - were read as keys nobody can split, and the gate blocked on the shape of a
    row whose shape was right.

    The wording is the centre's and is copied verbatim: this build writes no sentence of its own about a source's
    silence. A fixture the centre carries no statement for keeps the hole it has - `reason_not_recorded` says the
    read did not record why, and widening that to pass as a reason would be the same defect in the other direction.
    """
    if not isinstance(target, dict) or rec.get('kickoff_utc'):
        return target
    parts = str(rec.get('match_key') or '').split('|')
    if len(parts) < 2 or parts[1].strip().upper() != 'NA':
        return target
    # The key states the time is unknown and the row agrees with its own key. The flag is the same one
    # `a_dateless_key_the_centre_publishes` sets on the way into the index, set here so the row is complete the
    # moment it is built and a reader of either name reads the same fact.
    target['kickoff_time_unknown'] = True
    for field in ('kickoff_state', 'kickoff_reason_ar'):
        value = rec.get(field)
        if value not in (None, ''):
            target[field] = value
    return target


def unread_followed_row(rec, comp, fg=None, centre_updated_at=None):
    """The document and the index row for a followed fixture nothing has been read for.

    A fixture the feed follows belongs in the index even when nothing has been
    read for it. The population used to be "the fixtures something has been read for", so a followed fixture
    nobody happened to read was absent from the index outright, while data/fotmob_match_ids.json already carried
    a proved page id for every one of them. The row states that nothing was read instead of vanishing, and the
    denominator grows with the defect count rather than the ratio improving by subtraction. The document is
    written too, so the index never names a file that is not there; it carries the centre's own facts and no
    value this build did not read.

    `index_only` marks it, and the build treats it as no previous row at all.
    Without that mark the next cycle took the full-build path for these 26 fixtures and published the centre's own
    stadium, referee and round on rows that had none, so the same tree answered "how many rows carry a venue?"
    with 424 on the first build and 446 on the second. A number that depends on how many times the build has run
    is not a number. Unfreezing these fixtures is a separate change with its own budget, not a side effect of
    counting them.
    """
    mk = rec['match_key']
    absent = {f: 'not_probed' for f in HAS_FIELDS}
    doc = {'schema': 'match-details/2', 'match_key': mk, 'kickoff_utc': rec.get('kickoff_utc'),
           'competition_ar': comp, 'competition_full_ar': rec.get('competition_full_ar'),
           'home_ar': rec.get('home_ar'), 'away_ar': rec.get('away_ar'),
           'status': rec.get('status'), 'score': rec.get('score'),
           'absent': dict(absent), 'conflicts': [], 'renderings': [], 'probed': False, 'index_only': True}
    # Owner 2026-12-13 (parent): the broadcaster the centre states travels with an unread document too. Measured on
    # 2027-01-15|NA|ys:101667|ys:101745 (Premiero de Agosto x Al Ahly, Confederation Cup, a favourite): the centre
    # states «بي إن سبورت 3» and match_satellite_verified.json carries the row, the document carried no `channel`
    # block at all because this path was written before the block existed - so the card showed the match with no
    # station. The block is the same shape channel_block builds for every other document; nothing is invented, and a
    # row that states no channel still publishes no block.
    _channel = channel_block(rec, centre_updated_at)
    if _channel:
        doc['channel'] = _channel
    code = unread_reason_code(fg, rec)
    if code is None:
        # a row with no code is one this build did not read. When the reading phase spent its budget, that is
        # the reason and it is written; otherwise the older reason_not_recorded stays, because a read that
        # failed without a record is a different fact from a read that never started.
        code = 'not_read_this_cycle' if os.environ.get('MR_READ_BUDGET_SPENT') == '1' else 'reason_not_recorded'
    _carry_the_centres_kickoff_statement(rec, doc)
    why = NO_READ_REASONS[code]
    doc['no_read_reason_code'] = code
    doc['no_read_reason'] = why
    row = {'competition_ar': comp, 'home_ar': rec.get('home_ar'), 'away_ar': rec.get('away_ar'),
           'kickoff_utc': rec.get('kickoff_utc'), 'status': rec.get('status'),
           'has': {f: False for f in HAS_FIELDS}, 'has_city': False,
           'absent': dict(absent), 'conflicts': 0, 'probed': False, 'index_only': True,
           'file': os.path.join(OUT_DIR, slug(mk) + '.json'),
           'no_read_reason_code': code,
           'no_read_reason': why + ' (this fixture is followed and nothing has been read for it, so every block '
                                   'is not_probed: the row is in the index so the population includes it)'}
    _carry_the_centres_kickoff_statement(rec, row)
    return doc, row


def is_postponed_without_time(rec):
    """A postponed fixture the centre states no kickoff for, with the date it was scheduled on.

    Three facts have to be on the row before it is this case: `status: postponed`, `kickoff_time_unknown: true`,
    and a `date`. Without all three it is an ordinary unread fixture and nothing here applies.
    """
    return (str(rec.get('status') or '') == 'postponed'
            and rec.get('kickoff_time_unknown') is True
            and not rec.get('kickoff_utc')
            and bool(str(rec.get('date') or '')[:10]))


def postponed_row(rec, comp):
    """The document and the index row for a postponed fixture the centre states no kickoff for.

    A fixture the centre publishes as postponed is not a fixture to hide: the page is where the postponement is
    said, and the centre already carries the sentence and where it came from. Nothing can be read for a match that
    was not played, so every block is absent `not_probed` rather than a value this build did not witness, and the
    reason is copied verbatim - this build writes no wording of its own. `date` is the centre's own date, so the
    row can be placed on its day without a clock it does not have; `kickoff_utc` stays null.
    """
    mk = rec['match_key']
    absent = {f: 'not_probed' for f in HAS_FIELDS}
    doc = {'schema': 'match-details/2', 'match_key': mk, 'kickoff_utc': None,
           'date': rec.get('date'), 'kickoff_time_unknown': True,
           'competition_ar': comp, 'competition_full_ar': rec.get('competition_full_ar'),
           'home_ar': rec.get('home_ar'), 'away_ar': rec.get('away_ar'),
           'status': rec.get('status'), 'score': rec.get('score'),
           'absent': dict(absent), 'conflicts': [], 'renderings': [],
           'probed': False, 'index_only': True}
    row = {'competition_ar': comp, 'home_ar': rec.get('home_ar'), 'away_ar': rec.get('away_ar'),
           'kickoff_utc': None, 'date': rec.get('date'), 'kickoff_time_unknown': True,
           'status': rec.get('status'),
           'has': {f: False for f in HAS_FIELDS}, 'has_city': False,
           'absent': dict(absent), 'conflicts': 0, 'probed': False, 'index_only': True,
           'file': os.path.join(OUT_DIR, slug(mk) + '.json')}
    # The screen reads these three names flat off the row it parses (`data/LiveMatch.kt:700-702`), so the document
    # writes the names it reads and nothing nested beside them: two spellings of one fact is how a page comes to
    # show a state with no reason under it.
    for field in ('postponed_reason_ar', 'postponed_source_label', 'postponed_source_url'):
        value = rec.get(field)
        if value not in (None, ''):
            doc[field] = value
    return doc, row


def a_dateless_key_the_centre_publishes(match_key, row):
    """Whether this row's key states no kickoff time because the centre has not announced one.

    The centre keys a fixture it has no time for with `NA` in the time field and publishes `kickoff_utc: null` on
    the row, and the app draws that fixture from the centre - so a key with `NA` in it is a shape the screen
    already reads. Holding the details row out on that shape kept five fixtures the centre publishes off the
    details screen with no way to tell "no time announced" from "the build dropped it". The row says which it is:
    `kickoff_time_unknown` is set here, so a reader knows the time is absent from the source rather than missing
    from this build.

    A finished fixture is not this case. A match that was played has a kickoff somewhere, so a `NA` there is a
    defect in the row and the row stays held rather than publishing a played match with no time.
    """
    parts = str(match_key).split('|')
    if len(parts) < 2 or parts[1].strip().upper() != 'NA':
        return False
    if row.get('kickoff_utc') or str(row.get('status') or '') == 'finished':
        return False
    row['kickoff_time_unknown'] = True
    return True


def holds_out(match_key, row):
    """Whether the index holds this row out because its key carries no kickoff time.

    A key whose second field is not a time is unusable to a reader that splits it, so such a row is held out whole
    with its reason. Two shapes are the exception, and both are the centre's own: a postponed fixture states both
    facts that make a dateless key honest (`status: postponed` and `kickoff_time_unknown: true`) under the
    documented `postponed|ys:HOME|ys:AWAY` key, and a fixture the centre has no time for carries `NA` in the time
    field with `kickoff_utc: null` on its row. Holding either one out keeps a fixture the centre publishes off the
    screen, which is worse than a key a reader has to read the second field of before splitting it.
    """
    parts = str(match_key).split('|')
    if len(parts) >= 2 and re.match(r'^\d{1,2}:\d{2}$', parts[1].strip()):
        return False
    if (parts[0].strip() == 'postponed'
            and str(row.get('status') or '') == 'postponed'
            and row.get('kickoff_time_unknown') is True):
        return False
    if a_dateless_key_the_centre_publishes(match_key, row):
        return False
    return True


def proved_id(entry):
    """The FotMob match id an id entry proves, or None.

    Only an id whose page was read and carried this fixture's two teams counts: the map's own vocabulary is
    verified or found, and anything else is a lead rather than a proof.
    """
    if not isinstance(entry, dict) or entry.get('status') not in ('verified', 'found'):
        return None
    mid = str(entry.get('fotmob_id') or '')
    return mid if mid.isdigit() else None


def fix_proved_id(fix):
    """The id a record in data/fotmob_id_fixes.json proves, or None.

    A file one lane writes and no other lane reads is the whole disease in one line.
    scripts/resolve_fotmob_ids.py writes this file and until today only build_match_stats.py read it, so a proved
    id changed nothing on a details screen. Only a record the resolver marked verified counts; unverified,
    not_found and no_team_ids prove nothing and are never turned into an id.
    """
    if not isinstance(fix, dict) or fix.get('verified') is not True:
        return None
    mid = str(fix.get('new_id') or fix.get('fotmob_id') or '')
    return mid if mid.isdigit() else None


def merge_id_fixes(ids, fixes_doc):
    """Fill an id gap from the resolver's file, and never overwrite an id the map already proves."""
    # the resolver writes its records under `matches` (schema fotmob-id-fixes/1); the other two names are the
    # shapes an older reader guessed, kept so a file written either way still fills the map
    fixes = ((fixes_doc or {}).get('matches') or (fixes_doc or {}).get('fixes')
             or (fixes_doc or {}).get('ids') or {})
    filled = 0
    for mk, fix in fixes.items():
        if proved_id(ids.get(mk)):
            continue
        mid = fix_proved_id(fix)
        if not mid:
            continue
        ids[mk] = {'fotmob_id': mid, 'status': 'verified', 'proved_by': 'data/fotmob_id_fixes.json',
                   'evidence_url': fix.get('evidence_url'), 'kickoff_utc': fix.get('kickoff_utc')}
        filled += 1
    return filled


def id_map_written(doc, ids, resolved_now, fixes_filled, stamp=None):
    """The document this build writes to data/fotmob_match_ids.json, with a stamp for the write that made it.

    `generated_at` is the time this file was last written. It used to be set once, by the resolver, and the builder
    that rewrote the file every cycle left it alone: the map carried `2026-12-07T23:31:47Z` while its contents were
    forty seconds old, and every reader that takes that field as the file's age - the details index's source_stamps,
    its own checked_at_utc, build_match_h2h, build_match_stats, rekey_ys_lineups, resolve_fotmob_team_ids - reported
    a two day old file. A stamp is the moment its name says, not the moment of the last unrelated thing that happened
    to it. `resolved_by_build` keeps the detail of what this particular write put in.
    """
    out = dict(doc or {})
    at = stamp or time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
    out['ids'] = ids
    out['generated_at'] = at
    out['resolved_by_build'] = {
        'count': resolved_now, 'filled_from_fixes': fixes_filled, 'at_utc': at,
        'rule': 'written when scripts/resolve_fotmob_ids.one() proved the id against this fixture, or when a '
                'proved record in data/fotmob_id_fixes.json filled a gap'}
    return out


def id_map_should_write(resolved_now, fixes_filled, write):
    """Whether this build writes data/fotmob_match_ids.json.

    The write asked `resolved_now and write`, so a build that filled the map from
    data/fotmob_id_fixes.json and resolved nothing new of its own wrote nothing - the merge happened in memory and
    died with the process, and the published map kept going without it. The map is written when either half put an
    id in it; a build that changed neither still writes nothing.
    """
    return bool(write) and bool(resolved_now or fixes_filled)


def published_conflicts(index_rows):
    """How many conflict entries the published index actually carries.

    The running total is accumulated while each row is built, and a row can still be dropped from the index after
    that point (a fixture with no previous row and nothing read for it). A count that includes those entries is
    larger than the file it describes, so the number published under `counts.conflicts` is this sum over the rows
    the index really holds, and the entries left outside it are published beside it as `conflicts_dropped`.
    """
    return sum(int(r.get('conflicts') or 0) for r in (index_rows or {}).values())


REFRESH_WINDOW_HOURS = 6
REFRESH_MIN_MINUTES = 45
# the stamps that say when this build ran, not what it found: a value did not change because the file was rewritten
VALUE_STAMP_IGNORED = ('written_at', 'value_changed_at', 'renderings', 'conflicts', 'first_read')


def _epoch(stamp):
    """Seconds since the epoch for a read stamp, or None when it does not read as one."""
    text = str(stamp or '').split('#')[0].strip().replace('+00:00', 'Z')
    if text.endswith('Z'):
        text = text[:-1]
    for fmt, width in (('%Y-%m-%dT%H:%M:%S', 19), ('%Y-%m-%dT%H:%M', 16), ('%Y-%m-%d', 10)):
        try:
            return calendar.timegm(time.strptime(text[:width], fmt))
        except ValueError:
            continue
    return None


# The fixtures this build reads, by kickoff: a day behind and three ahead. Outside it a fixture is not "not probed"
# - it is outside the window, and the row says so. Measured 2026-12-12: 674 documents sat `not_started` against a
# 900-second read budget, so most of them could not be read in a cycle and every one of them said `not_probed`, which
# reads like a promise nobody kept. Preston x Middlesbrough (kickoff 11 hours out, a verified FotMob id on disk) was
# one of 29 fixtures with venue, h2h and form all empty and all `not_probed`.
READ_WINDOW_BACK_HOURS = 24
READ_WINDOW_AHEAD_HOURS = 72


def in_read_window(rec, now=None):
    """Whether this fixture's kickoff is inside the window this build reads (24 hours back, 72 forward).

    A fixture outside it is not read this cycle and its row says `outside_read_window` rather than `not_probed`: the
    difference between "nobody has read this yet" and "this build does not read this yet" is the whole reason a reader
    asks the question again a week later.
    """
    kick = str((rec or {}).get('kickoff_utc') or '')
    try:
        when = calendar.timegm(time.strptime(kick, '%Y-%m-%dT%H:%M:%SZ'))
    except ValueError:
        return False
    at = now if now is not None else time.time()
    return -READ_WINDOW_BACK_HOURS * 3600 <= (when - at) <= READ_WINDOW_AHEAD_HOURS * 3600


def read_order(rows, now=None):
    """The fixtures inside the read window first, nearest kickoff first, then the rest in their own order.

    The budget is 900 seconds and the population is larger than it: whatever order the centre lists them in decides
    who gets read. A match eleven hours out is what the screen is opened for, and it was queued behind fixtures days
    away - so the queue now follows the kickoff, not the file.
    """
    at = now if now is not None else time.time()
    inside = [r for r in rows if in_read_window(r, at)]
    outside = [r for r in rows if not in_read_window(r, at)]
    inside.sort(key=lambda r: str(r.get('kickoff_utc') or ''))
    return inside + outside


# 2026-12-13 (audit): a document outside the refresh window is never rebuilt by any cycle - the code says so
# itself ("fixtures outside the read window, which no future build will rebuild"), so a rule fixed in this builder
# reaches new documents and never the ones already published. `--rebuild-keys FILE` names the keys this run must
# rebuild whatever the window and the 45-minute rule say: one list, one run, one index rewrite. It changes no other
# row's decision.
REBUILD_KEYS = set()


def load_rebuild_keys(path):
    """match_keys from a file: one per line, blank lines and #comments ignored, or a JSON array."""
    keys = set()
    try:
        with open(path, encoding='utf-8') as f:
            raw = f.read()
    except OSError as e:
        print('--rebuild-keys: cannot read %s (%s) - nothing is forced this run' % (path, e))
        return keys
    try:
        parsed = json.loads(raw)
    except ValueError:
        parsed = None
    if isinstance(parsed, list):
        return {str(k).strip() for k in parsed if str(k).strip()}
    for line in raw.splitlines():
        line = line.strip()
        if line and not line.startswith('#'):
            keys.add(line)
    return keys


def in_refresh_window(rec, now=None, hours=REFRESH_WINDOW_HOURS):
    """Whether a fixture is close enough to its kickoff that its page is worth reading again.

    A published row used to be read once and never again, so a lineup read a day before the ball could sit on the
    screen until the match started. The bound lives here rather than in the cron expression, for the same reason
    the id-resolve window does: a bound that lives in a schedule disappears the day somebody edits the schedule.
    A key named by `--rebuild-keys` is always inside it.
    """
    if str((rec or {}).get('match_key') or '') in REBUILD_KEYS:
        return True
    when = _epoch((rec or {}).get('kickoff_utc'))
    if when is None:
        return False
    return abs(when - (now if now is not None else time.time())) <= hours * 3600


def refresh_due(rec, prev_row, now=None):
    """Whether a fixture already read should be read again this cycle.

    Inside the window a row is re-read at most once every 45 minutes, which the 30-minute cycle turns into roughly
    one read an hour: enough to catch a lineup published before kickoff, and few enough that one page is not asked
    twice for nothing. Outside the window the old rule stands - one read, when nothing had been read for it.
    """
    if not in_refresh_window(rec, now):
        return False
    if str((rec or {}).get('match_key') or '') in REBUILD_KEYS:
        return True
    was = _epoch((prev_row or {}).get('last_read_at'))
    if was is None:
        return True
    return ((now if now is not None else time.time()) - was) >= REFRESH_MIN_MINUTES * 60


# 2026-12-12 (parent): the 6-hour refresh window reads a fixture at T-6h and then guarantees nothing before the
# ball. Measured by the commentator lane: the shortest gap between a name appearing and kickoff was 1.9 hours, and
# the median 46.4 - so names do appear in the last two hours, after the refresh window has stopped looking. A row
# read at T-6h whose commentator is announced at T-1.9h stays `absent` and the card says there is no commentator
# while one has been announced.
#
# The final window is 90 minutes, not 60, to cover the 1.9 with margin, and it is narrow on purpose:
#   - only before kickoff (after it, the row has a score to read and the page is not the question);
#   - only for a row still missing a field the card prints - a row with its commentator, referee and stadium does
#     not need a second read in the last hour;
#   - once per row, stamped `final_read_at`, so a 30-minute cycle cannot read one match three times in that hour.
FINAL_READ_MINUTES = 90
FINAL_READ_FIELDS = ('commentator', 'referee', 'stadium')


def missing_card_fields(rec):
    """The fields the card prints that this row has no value for, by the field the screen reads."""
    rec = rec or {}
    out = []
    if not str(rec.get('commentator_ar') or '').strip() and not any(
            isinstance(c, dict) and str(c.get('commentator_ar') or '').strip()
            for c in (rec.get('commentators') or [])):
        out.append('commentator')
    if not (str(rec.get('referee_ar') or '').strip() or str(rec.get('referee_latin') or '').strip()):
        out.append('referee')
    if not str(rec.get('stadium_ar') or '').strip():
        out.append('stadium')
    return out


def in_final_read_window(rec, now=None):
    """Whether the fixture is inside the last 90 minutes before kickoff."""
    when = _epoch((rec or {}).get('kickoff_utc'))
    if when is None:
        return False
    left = when - (now if now is not None else time.time())
    return 0 <= left <= FINAL_READ_MINUTES * 60


def final_read_due(rec, prev_row, now=None):
    """A row inside its last 90 minutes, still missing a card field, and never given its final read."""
    if not in_final_read_window(rec, now):
        return False
    if not missing_card_fields(rec):
        return False
    return _epoch((prev_row or {}).get('final_read_at')) is None


def read_decisions(rec, prev_row, now=None):
    """Two independent questions about one row, and neither one is `probed`.

    `probed` says a page was once fetched for this fixture. It does not say the row was ever read, and it was the
    gate on both questions - so a row carrying a read and no probe fell between them and was never read again
    (52 rows in the served index of 12:26:50Z, 19 of them inside the +/-6h window), while a row carrying a probe
    and no read was read only if it happened to fall inside the window (310 rows).

    Returns `(due, read_here)`: `due` when a row that has a read is read again this cycle, `read_here` when the row
    gets its first read. `read_here` is false while `due` is true so the refresh branch stays the only place a due
    row is fetched - one row is never asked for twice in the same cycle.
    """
    due = refresh_due(rec, prev_row, now)
    prev_read = bool(prev_row) and not prev_row.get('index_only')
    return due, (not prev_read or due) and not due


def published_values(doc):
    """The values a document publishes, without the stamps that only say when this build ran."""
    if not isinstance(doc, dict):
        return None
    return {k: v for k, v in doc.items() if k not in VALUE_STAMP_IGNORED}


def in_resolve_window(rec, now=None, days=ID_RESOLVE_WINDOW_DAYS, back_days=None):
    """Whether a fixture is close enough to now that resolving its id is worth a request.

    The bound lives here rather than in the cron expression, because a bound that lives
    in a schedule is a bound that disappears the day somebody edits the schedule.

    Forward and backward are separate numbers: forward is how soon a read will use the id, backward is how far the
    h2h backfill still reads. A single `days` on both sides either starved the backfill (ten days, measured: 486
    played fixtures queued behind a closed window) or bought ids for fixtures nothing reads yet.
    """
    kick = str((rec or {}).get('kickoff_utc') or '')
    try:
        when = calendar.timegm(time.strptime(kick, '%Y-%m-%dT%H:%M:%SZ'))
    except ValueError:
        return False
    back = ID_RESOLVE_BACK_DAYS if back_days is None else back_days
    at = now if now is not None else time.time()
    if when >= at:
        return when - at <= days * 86400
    return at - when <= back * 86400


def resolve_id(rec, ids, resolve_module=None):
    """Resolve one fixture's FotMob id with the resolver's own proof and write it into the map.

    The proof is not re-implemented here. scripts/resolve_fotmob_ids.one() identifies a
    fixture by kickoff minute plus both team ids on the team page and then opens the match page to prove it, and
    that rule stays in one place. A resolve that fails the proof is returned with its reason and never becomes an
    id: a wrong id puts another match's stadium on a screen, a missing id leaves a page empty and says why.
    """
    mk = rec['match_key']
    if resolve_module is None:
        try:
            import resolve_fotmob_ids as resolve_module  # noqa: PLC0415 - the resolver is imported only when used
        except Exception as e:  # noqa: BLE001
            return {'status': 'resolver_unavailable', 'reason': '%s: %s' % (type(e).__name__, e)}
    try:
        _key, result = resolve_module.one(dict(rec), resolve_module.load_maps())
    except Exception as e:  # noqa: BLE001
        result = {'status': 'resolver_error', 'reason': '%s: %s' % (type(e).__name__, e)}
    result = dict(result or {})
    result['resolved_at_utc'] = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
    mid = fix_proved_id(result)
    if mid:
        ids[mk] = {'fotmob_id': mid, 'status': 'verified', 'proved_by': 'resolve_fotmob_ids.one',
                   'evidence_url': result.get('evidence_url'), 'kickoff_utc': result.get('kickoff_utc'),
                   'resolved_at_utc': result['resolved_at_utc']}
    return result


def index_stamps(centre_updated_at, built_at=None):
    """The index's own build time, with the stamps it was derived from kept beside it.

    This field used to carry match_center.json's stamp, so a field named updated_at
    reported the age of another file. A reader measuring whether this index was current concluded it was stale
    when it had just been rebuilt, and that mistake cost a night. updated_at is now when this file was written.
    Every stamp it derives from stays beside it under its own name and is never merged into it.

    2026-12-10: the index had a write stamp and no read stamp, so `check_layer_freshness.py` could not judge it -
    it looks for `source_read_at` or `generated_at`, found neither, and the layer was never judged at all. Three
    fields now, three different questions: `updated_at` and `generated_at` are when this file was written,
    `source_read_at` is when its source was last read (the centre's own stamp), which is the only one an age gate
    may judge. The newest read among the sources it derives from is the moment this build last read anything; the
    age of each source on its own is already published in `source_stamps` and is a different question.
    """
    built = built_at or time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
    out = {'updated_at': built, 'generated_at': built, 'centre_updated_at': centre_updated_at}
    if centre_updated_at:
        out['source_read_at'] = centre_updated_at
    return out


def first_read_attempt(rec, g365, fotmob_map, mk, game_reader=None, page_reader=None):
    """The pages worth reading for a fixture nothing has been read for yet, or None.

    The lineup index is not a read, and its line is never coverage. A `file: null` entry
    says a lineup source looked at this fixture; it is not a page about this match, it carries no venue, no referee
    and no coach, and it is why nine followed fixtures tonight were named not_indexed every cycle while a resolved
    365 game id and a verified FotMob id sat in the maps.

    Two pages are tried, and each has to say which match it is about before anything from it is published: the 365
    game the resolver proved (its own two competitor names against this row) and the FotMob match page behind a
    proven id (its own stated kickoff against this row's kickoff). A page that names another fixture is a page this
    build did not read, so it produces no read here.

    Returns {'reads': [...], 'page': <parsed match page or None>} when at least one page answered for this fixture,
    and None when none did - which is the same fact the row published before, only now measured instead of assumed.
    """
    game_reader = game_reader or game_365
    page_reader = page_reader or match_page
    reads, page = [], None
    if not str((rec or {}).get('kickoff_utc') or '').startswith('20'):
        # a fixture with no kickoff time cannot have a page confirmed against it, and the row it would produce
        # is the one the build holds back anyway (held: the key carries no kickoff). No read, no fetch.
        return None
    fid = pick(g365, rec)
    if isinstance(fid, int):
        game = game_reader(fid) or {}
        g = game.get('game') if not game.get('error') else None
        if isinstance(g, dict) and name_close((g.get('homeCompetitor') or {}).get('name') or '',
                                              rec.get('home_ar') or '') \
                and name_close((g.get('awayCompetitor') or {}).get('name') or '', rec.get('away_ar') or ''):
            reads.append({'source': S_365, 'source_url': GAME_365_URL % fid,
                          'read_at_utc': game.get('_read_at_utc'), 'id': fid})
    mapped = fotmob_map.get(mk) or {}
    mid = str(mapped.get('fotmob_id') or '') if mapped.get('status') in ('verified', 'found') else ''
    if mid.isdigit():
        got = page_reader(mid) or {}
        if not got.get('error') and page_is_this_fixture(rec, got):
            page = got
            reads.append({'source': S_FOTMOB_MATCH, 'source_url': got.get('source_url'),
                          'read_at_utc': got.get('read_at_utc'), 'id': mid})
        elif not got.get('error'):
            print('ATTEMPT PAGE NOT THIS FIXTURE %s fotmob %s: page says kickoff %s, fixture is %s'
                  % (mk, mid, got.get('kickoff_utc'), rec.get('kickoff_utc')))
    if not reads:
        return None
    return {'reads': reads, 'page': page}



def team_page_for(tid, club_profile, team_blocks):
    """The team page block for a fixture team id, only when the club profile for that same id names one club.

    The club profile is keyed by the id the fixture row itself carries (`home_team_id`, its own note says so);
    the team page block is keyed by the source's team id. Measured on the 1063 centre rows: the two exist
    together for 1463 sides and agree on the club's Latin name on 1463 of them, and a team page never exists
    without a club profile. This refuses the block where they disagree - a team page filed under another club's
    id would put that club's stars and table on this screen, which is worse than an empty block.
    """
    tid = str(tid or '')
    tb = (team_blocks or {}).get(tid)
    if not tb:
        return None
    cp = (club_profile or {}).get(tid) or {}
    cp_name = cp.get('name_latin')
    tb_name = tb.get('name_latin')
    if tb_name:
        path = name_gate(cp_name, tb_name)
        if not path:
            return None
    else:
        # A block that states the source has no Latin name is not refused for the gap. Its Arabic name is the
        # witness it carries: where the club profile has an Arabic name too, the two are compared; where it
        # does not, nothing can be compared and the block says `name_ar_only_unverified` instead of passing
        # itself off as verified.
        if tb.get('name_latin_absent') != 'no_latin_in_source':
            return None
        cp_ar = cp.get('name_ar')
        if cp_ar and tb.get('name_ar'):
            if not same_name(cp_ar, tb.get('name_ar')):
                return None
            path = 'name_ar_same_name'
        else:
            path = 'name_ar_only_unverified'
    out = dict(tb)
    out['gate_path'] = path
    return out


S_STATS_FILE = 'match_stats.json'
S_LINEUPS_FILE = 'expected_lineups.json'
# The table fields carried from match_stats: the team page states only position, points and played, so the
# wins/draws/losses and the goals a reader compares are a different block from the same source family.
TABLE_CARRIED_FIELDS = ('position', 'points', 'played', 'wins', 'draws', 'losses',
                        'goal_difference', 'goals_for', 'goals_against')


def lineup_identity(date, home_id, away_id):
    """The identity two of our own files share for a fixture: the day and the two club ids, never the clock.

    The centre keys a fixture whose kickoff it does not state as `...|NA|...` while the lineup lane carries the
    time it read, so joining on the whole key drops the XI on exactly the fixtures whose clock the centre lacks.
    """
    ids = []
    for value in (home_id, away_id):
        try:
            ids.append(str(int(value)))
        except (TypeError, ValueError):
            return None
    day = str(date or '')[:10]
    if len(day) != 10 or len(set(ids)) != 2:
        return None
    return '%s|%s' % (day, '|'.join(sorted(ids)))


def lineup_identity_from_key(key):
    """The same identity, read off a `date|HH:MM|ys:<id>|ys:<id>` key."""
    parts = str(key or '').split('|')
    if len(parts) < 4:
        return None
    return lineup_identity(parts[0], parts[2].split(':')[-1], parts[3].split(':')[-1])


def lineups_carried(lineup_entry, absent):
    """Who each side starts with, carried from the lineup lane's file with the page it was read from.

    The screen opens one document per match, so the XI has to travel with the venue and the referee or it never
    reaches the screen. Nothing is decided here: the rows are the lineup file's own, and a side it does not have
    an XI for leaves no block and a written reason instead of eleven invented names.
    """
    if not lineup_entry:
        absent['lineups'] = 'not_in_expected_lineups: the lineup lane does not carry this fixture'
        return None
    out = {}
    for side in ('home', 'away'):
        s = lineup_entry.get(side) or {}
        rows = []
        for p in (s.get('starters') or []):
            row = {k: p[k] for k in ('name_ar', 'name_latin', 'shirt_number', 'position', 'position_ar', 'photo',
                                     'player_id', 'player_id_source')
                   if p.get(k) not in (None, '')}
            # 2026-12-13 (parent): a lineup row carries the player id the source states, so two players with one
            # Arabic name are two rows a reader (and a join) can tell apart. The id is read from the photo path when
            # the lane did not write it as a field, and the field names its source.
            _pid, _pid_src = player_identity_of(row, photo_key='photo')
            if _pid and not row.get('player_id'):
                row['player_id'] = _pid
                row['player_id_source'] = _pid_src
            # 2026-12-13 (parent): a placeholder is not a photo here either. Measured 0 such rows today, and the
            # guard is here so the class cannot arrive through the lineup lane unnoticed.
            if row.get('photo'):
                _real = real_photo(row['photo'])
                if _real is None:
                    row.pop('photo', None)
                    row['photo_absent'] = PHOTO_ABSENT_PLACEHOLDER
                else:
                    row['photo'] = _real
            # owner rule 2026-12-11: a field named `_ar` never carries a Latin spelling. The lineup lane wrote the
            # Latin original into `name_ar` for a player it had no Arabic for (260 rows in expected_lineups.json on
            # this date), and the screen prints what it is handed, so the field read Latin while claiming Arabic.
            # The name is not lost: it stays in `name_latin`, and the row says what is missing.
            if row.get('name_ar') and name_script.script_of(row['name_ar']) != 'ar':
                row['name_latin'] = row.get('name_latin') or row['name_ar']
                row.pop('name_ar', None)
                row['name_needs_arabic'] = True
            if row.get('name_ar') or row.get('name_latin'):
                rows.append(row)
        if not rows:
            absent['lineups_' + side] = (
                'no_starters_stated: expected_lineups.json carries this fixture but this side has no XI (state %s)'
                % (s.get('status') or 'unknown'))
            continue
        # 2026-12-13 (audit): 21 published documents carried a confirmed XI and no page - the lineup lane wrote the
        # URL off the side and the shard states it once at the top. A sheet publishes with the page it was read from
        # or it does not publish: the fixture keeps a written reason instead of eleven names nobody can point at.
        if not s.get('source_url'):
            absent['lineups_' + side] = (
                'no_page: expected_lineups.json carries this XI with no source_url, so it is not published')
            continue
        out[side] = {'team_ar': s.get('team_name_ar'), 'formation': s.get('formation'),
                     'status': s.get('status'), 'status_label_ar': s.get('status_label_ar'),
                     'source': s.get('source'), 'source_url': s.get('source_url'),
                     'read_at_utc': s.get('first_seen_utc'), 'rows': rows}
    return out or None


def team_numbers_block(doc, absent):
    """The club-information block, assembled only from sources this project is allowed to publish.

    Owner 2026-12-13 (parent 23:08): the block the details screen draws its "team numbers" from was `teamInfo` in
    `match_stats.json`, and it existed on 1 of 424 rows - not because the data was thin but because its only writer
    read FotMob team pages, which the owner excludes (`not_permitted_source`). The block is rebuilt here from the
    two things this document already computes:

      * `form` - the side's last five results, derived from the centre's own finished matches. Present on 787 of
        806 rows; the rest say `insufficient_history`.
      * `in_competition_top20` - the competition's scorer and assist lists with this side's players marked inside
        them. The name says what the number is. The old block called one player `top_scorer`, which is a different
        claim and a false one when the club's best man is ninth in the league: the field is not published under
        that name at all.
      * `team_rating` - no permitted source publishes a rating, so the block carries no number and the reason is
        written once under `absent_global`. A zero or an estimate would be a number nothing stands behind.
    """
    sides = {}
    for side in ('home', 'away'):
        team = (doc.get('teams') or {}).get(side) or {}
        block = {}
        form = (doc.get('form') or {}).get(side)
        if isinstance(form, dict) and form.get('last5'):
            block['form'] = {'last5': form['last5'], 'count': form.get('count', form.get('available')),
                             'derived': True, 'source': form.get('source') or 'match_center',
                             'note': 'the last results from the centre, not from a team page'}
        top = {}
        for key, field in (('scorers', 'top_scorer'), ('assists', 'assists_leader')):
            entry = team.get(field)
            if isinstance(entry, dict):
                top[key] = entry
        if top:
            block['in_competition_top20'] = top
        if block:
            sides[side] = block
    if not sides:
        return None
    out = dict(sides)
    out['absent_global'] = {'team_rating': TEAM_RATING_ABSENT}
    out['note'] = ("built here from the centre's own results and our competition lists; the competition list is "
                   "named as a competition list, never as the club's own scorer")
    return out


def stats_carried(rec, srow, absent):
    """Nothing is carried out of `match_stats.json` any more.

    The four blocks this function used to copy - the full table, the club rating, the top scorer and the assist
    leader - all came out of `teamInfo`, and every one of the 244 sides in that block was read on 2026-12-04T22:43
    from a FotMob team page whose `source_url` the publish guard has since replaced with `not_permitted_source`.
    The table is now computed from `competition_standings.json` (`table_full_from_standings`), the scorer blocks
    from `competition_scorers.json` (`scorers_from_competition`), and the club rating has no permitted source at
    all, so the row names it instead of publishing it.

    The name stays and returns nothing: the row loop and the tests reach it by name, and a name that answers
    "nothing" is a better thing to leave behind than a deleted one.
    """
    return {}


def form_opponent_ar(doc, rec, srow):
    """The Arabic name of the opponent on each of the last five, joined on the kickoff the stats file states.

    The team page prints the opponent in Latin, and the screen is Arabic. The stats lane already holds the same
    five fixtures with both names and both club ids, so the join is on the kickoff plus which id is ours: a row the
    stats file does not carry keeps no Arabic name rather than a guessed one.
    """
    srow = srow or {}
    for side in ('home', 'away'):
        fb = (doc.get('form') or {}).get(side)
        if not fb:
            continue
        ti = (srow.get('teamInfo') or {}).get(side) or {}
        last5 = ((ti.get('form') or {}).get('last5') or [])
        if not last5:
            continue
        by_date = {r.get('date_utc'): r for r in last5 if r.get('date_utc')}
        our_id = rec.get('home_team_id') if side == 'home' else rec.get('away_team_id')
        for row in (fb.get('last5') or []):
            m = by_date.get(row.get('date'))
            if not m:
                continue
            if our_id is not None and str(m.get('home_id')) == str(our_id):
                row['opponent_ar'] = m.get('away')
            elif our_id is not None and str(m.get('away_id')) == str(our_id):
                row['opponent_ar'] = m.get('home')
            if row.get('opponent_ar'):
                row['opponent_ar_source'] = '%s -> teamInfo.%s.form.last5' % (S_STATS_FILE, side)
                row['opponent_ar_read_at_utc'] = (ti.get('form') or {}).get('read_at_utc') or ti.get('read_at_utc')


def name_the_missing_team_name(doc, side, tid, tb):
    """Say why a side of `teams` carries a block and no club name, instead of leaving the key out in silence.

    Owner 2026-12-12 (parent): «٢٨١ صف في المستند اسم النادي للجهة دي فاضي … يا من المصدر، يا fallback من المركز وقت
    البناء، ولو الاتنين مش متاحين الصف يتعلّم إن السبب `team_name_absent` مش إنه يخرج ساكت.»

    Measured on the served tree at 2026-12-12T01:51Z: 77 sides carried a `teams.<side>` block holding a crest and
    `provenance` and nothing else, with no `absent` entry anywhere - a club with no name, which reads the same as a
    club with no coach and no key. 74 of the 77 have no team id on the row at all, 2 have an id and no club page, 1
    is a document the index does not name. The name is the key the coach and the Arabic name hang off, so the row
    says which of the three left it nameless rather than saying nothing.
    """
    block = (doc.get('teams') or {}).get(side)
    if not isinstance(block, dict) or not block:
        return 0
    if str(block.get('name_latin') or '').strip():
        return 0
    if not str(tid or '').strip():
        why = ('team_name_absent: this side has no team id on the row, so no club page was named and no name '
               'could be read')
    elif not tb:
        why = 'team_name_absent: no club page was read for this team id'
    else:
        why = 'team_name_absent: the club profile and the team page both state no name'
    doc.setdefault('absent', {})['teams.%s.name_latin' % side] = why
    return 1


def team_info_block(side, tid, club_profile, tb, crests, now=None):
    """What a source states about one club, for the info half of the details screen.

    Every value names the page it came from and when that page was read. Nothing is invented and nothing is
    defaulted: a club with no profile entry and no team page gets no block, and the row says why in `absent`.
    The club's own ground is deliberately NOT here - `venue` on the same document is the ground this match is
    played at, which is a different fact and can be a different stadium (club_profile/index.json says so).
    """
    tid = str(tid or '')
    cp = club_profile.get(tid) or {}
    tb = tb or {}
    out, prov = {}, {}
    read = cp.get('read') or {}

    def put(key, value, source, url, when):
        if value in (None, '', [], {}):
            return
        out[key] = value
        prov[key] = pv(source, url, when)

    if cp.get('name_latin'):
        put('name_latin', cp.get('name_latin'), S_CLUB_PROFILE, read.get('source_url'), read.get('read_at_utc'))
    elif tb.get('name_latin'):
        # The club profile has no entry for this id and the team page states the club's own name. The name is the key
        # the coach and the Arabic name hang off (owner 2026-12-12), so it is taken from the page that states it
        # rather than left empty beside a crest. Measured on the served tree at 2026-12-12T01:51Z: 77 sides carried a
        # block with a crest and no name at all, and every one of them said nothing about why.
        put('name_latin', tb.get('name_latin'), S_TEAM_PAGE, tb.get('source_url'), tb.get('read_at_utc'))
    put('country_code', cp.get('country_code'), S_CLUB_PROFILE, read.get('source_url'), read.get('read_at_utc'))
    put('city', cp.get('city'), S_CLUB_PROFILE, read.get('source_url'), read.get('read_at_utc'))
    put('colour', cp.get('colour'), S_CLUB_PROFILE, read.get('source_url'), read.get('read_at_utc'))
    put('season', cp.get('season'), S_CLUB_PROFILE, read.get('source_url'), read.get('read_at_utc'))
    lg = cp.get('league') or {}
    if lg.get('name_latin'):
        league = {}
        for k in ('id', 'name_latin'):
            if lg.get(k) is not None:
                league[k] = lg[k]
        put('league', league, S_CLUB_PROFILE, read.get('source_url'), read.get('read_at_utc'))
    # the team page's own numbers: its season row, its scoring rate and its next fixture
    tb_url, tb_read = tb.get('source_url'), tb.get('read_at_utc')
    tbl = tb.get('table') or {}
    if tbl:
        row = {}
        for k in ('position', 'points', 'played'):
            if tbl.get(k) is not None:
                row[k] = tbl[k]
        put('table', row, S_TEAM_PAGE, tb_url, tb_read)
    ss = tb.get('season_stats') or {}
    if ss:
        rate = {}
        for k in ('goals_per_match', 'conceded_per_match', 'clean_sheets', 'yellow_cards', 'red_cards'):
            if ss.get(k) is not None:
                rate[k] = ss[k]
        put('season_stats', rate, S_TEAM_PAGE, tb_url, tb_read)
    sq = tb.get('squad') or {}
    if sq:
        squad = {}
        for k in ('count', 'avg_age', 'market_value_total'):
            if sq.get(k) is not None:
                squad[k] = sq[k]
        put('squad', squad, S_TEAM_PAGE, tb_url, tb_read)
    nm = tb.get('next_match') or {}
    if nm.get('date'):
        nxt = {}
        for k in ('date', 'competition', 'home', 'away', 'is_home', 'match_url'):
            if nm.get(k) not in (None, ''):
                nxt[k] = nm[k]
        if tb_read:
            # the read stamp rides on the block itself as well as in provenance: the date below is what the
            # screen draws, and how old that reading is has to be readable without opening another map
            nxt['read_at_utc'] = tb_read
        when = _epoch(nxt.get('date'))
        if when is not None and when <= (now if now is not None else time.time()):
            # "next" is a claim about the clock. A match that has kicked off is not next, and a page read
            # before it kicked off still carries it as next: the block is not published and the team says why,
            # instead of a past date drawn under a word that means the future
            out['next_match_absent'] = 'kickoff_passed'
        else:
            put('next_match', nxt, S_TEAM_PAGE, tb_url, tb_read)
    crest = crests.get(tid) or {}
    if crest.get('crest'):
        put('crest', crest['crest'], S_CRESTS, crest.get('source_url'), crest.get('read_at_utc'))
    if tb.get('gate_path'):
        # the gate records which name path let this block through, so a reviewer sees it passed on containment
        # and not on an exact name
        put('name_gate', tb.get('gate_path'), S_TEAM_PAGE, tb.get('source_url'), tb.get('read_at_utc'))
    if not out:
        return None
    out['provenance'] = prov
    return out


def player_entry(p, names, tb):
    """One player: his Arabic name only when a source states it, his numbers only when the page carries them.

    2026-12-11 (parent): what this join may supply is the Arabic rendering of a Latin string, and nothing else.
    `محمد صلاح` is the correct Arabic for "Mohamed Salah" whichever Salah he is, so a name match here is not a claim
    about which man the row belongs to - it is answering how this string is written in Arabic. The identity-bearing
    thing was the numbers, and the numbers come off the row this page printed, never off the map.

    The id is still tried first, because where an id exists it is strictly better and costs nothing: the row's
    `player_id` is the id of the source that printed it (FotMob), the map's `athlete_id` is 365's, and measured on
    2026-12-11 the two spaces share nothing at all - 1,026 star rows, every one with an id, none of them in the map.
    So the id branch is a door that is closed today and correct the day it opens. The name branch labels itself with
    `name_ar_matched_by`, the same way the scorers lane does.

    The moment this function starts supplying a club, a position, a nationality or a shirt number, it is claiming an
    identity and it must have an id. That line is the whole point of the distinction.
    """
    pid = str(p.get('player_id') or '')
    e = {}
    if isinstance(names, tuple):
        exact, by_norm = (names + ({}, {}))[:2]
        by_id = names[2] if len(names) > 2 else {}
    else:
        exact, by_norm, by_id = (names or {}), {}, {}
    latin = str(p.get('name_latin') or '')
    cur, how = None, None
    if pid and pid in by_id:
        cur, how = by_id[pid], 'athlete_id'
    elif latin in exact:
        cur, how = exact[latin], 'exact_name'
    elif by_norm.get(norm(latin)):
        cur, how = by_norm[norm(latin)], 'folded_name'
    cur_ar = None
    if isinstance(cur, dict):
        cur_ar = cur.get('ar') or cur.get('name_ar')
    elif isinstance(cur, str):
        cur_ar = cur
    if cur_ar:
        e['name_ar'] = cur_ar
        e['name_ar_source'] = 'source'
        e['name_ar_source_url'] = (cur.get('source_url') if isinstance(cur, dict) else None) or None
        e['name_ar_matched_by'] = how
    elif pid and (_id_ar := arabic_names_by_id.lookup(pid, 'player', 'fotmob')):
        # the id is the row's own, and the Arabic was read off a page that stated this id and this name together:
        # a link, not a match on a string. This is the door the docstring above said would open.
        e['name_ar'] = _id_ar
        e['name_ar_source'] = 'source'
        e['name_ar_matched_by'] = 'player_id'
    elif p.get('name_ar') and p.get('name_ar_source') == 'curated':
        e['name_ar'] = p['name_ar']
        e['name_ar_source'] = 'curated'
    elif p.get('name_ar'):
        # a rule-built spelling is never shown as the name (the same rule the referee and coach blocks follow),
        # and it is not carried beside the Latin name either
        e['name_ar_absent'] = 'not_published'
    for k in ('name_latin', 'shirt_number', 'position', 'photo', 'country'):
        if p.get(k) not in (None, '', []):
            e[k] = p[k]
    if pid:
        e['player_id'] = p.get('player_id')
    nums = {}
    for k in ('goals', 'assists', 'contributions', 'rating', 'appearances'):
        if p.get(k) is not None:
            nums[k] = p[k]
    if nums:
        e['numbers'] = nums
    e['source'] = S_TEAM_PAGE
    e['source_url'] = p.get('source_url') or tb.get('source_url')
    e['read_at_utc'] = tb.get('read_at_utc')
    return e


PLAYER_STAT_COUNTS = (('goals', 27), ('assists', 26), ('shots', 3), ('minutes', 30),
                      ('interceptions', 41), ('clearances', 40))
# The two the source prints as a fraction: "56/67 (84%)" is 56 accurate passes out of 67, and "3/4 (75%)" is 3
# tackles won out of 4. Both numbers are kept so the percentage is never the only thing that survives.
PLAYER_STAT_FRACTIONS = (('accurate_passes', 19, 'passes'), ('tackles', 39, 'tackles_attempted'))


def stat_count(value):
    """The count the source prints, as a number: "90'" -> 90, "56/67 (84%)" -> 56, "0" -> 0, absent -> None."""
    m = re.match(r'\s*(\d+)', str(value if value is not None else ''))
    return int(m.group(1)) if m else None


def player_match_stats(game, game_id):
    """What 365 states for each player in this game, under the names it numbers the stats with.

    The game is the one the venue and the referee are read from, so this costs no request of its own. Reading by
    the source's own type id rather than by the printed name: the name is Arabic prose that follows whichever
    language the page was asked in, while 19 is accurate passes on every competition read (checked on 4804769,
    الدوري المصري, 2026-12-10). A type the source does not state for a player has no key on his row - the row is
    never padded with a zero - and a player it states nothing for is left out rather than listed empty. Nothing is
    renamed: 365 publishes no blocks, so interceptions and clearances are published as themselves and no field here
    borrows that word.
    """
    g = (game or {}).get('game') or {}
    members = {m.get('id'): m for m in (g.get('members') or []) if isinstance(m, dict)}
    out = {}
    for side, key in (('home', 'homeCompetitor'), ('away', 'awayCompetitor')):
        comp = g.get(key) or {}
        rows = []
        for m in ((comp.get('lineups') or {}).get('members') or []):
            if not isinstance(m, dict):
                continue
            who = members.get(m.get('id')) or {}
            name = who.get('name')
            if not name:
                continue
            row = {'name_ar': name}
            if who.get('jerseyNumber') is not None:
                row['shirt_number'] = who['jerseyNumber']
            position_ar = (m.get('position') or {}).get('name')
            if position_ar:
                row['position_ar'] = position_ar
            stated = {s.get('type'): s.get('value') for s in (m.get('stats') or []) if isinstance(s, dict)}
            for field, stat_type in PLAYER_STAT_COUNTS:
                count = stat_count(stated.get(stat_type))
                if count is not None:
                    row[field] = count
            for field, stat_type, out_of_field in PLAYER_STAT_FRACTIONS:
                count = stat_count(stated.get(stat_type))
                if count is None:
                    continue
                row[field] = count
                parts = str(stated.get(stat_type)).split('/')
                if len(parts) > 1:
                    out_of = stat_count(parts[1])
                    if out_of is not None:
                        row[out_of_field] = out_of
            if any(k in row for k, _t in PLAYER_STAT_COUNTS) or any(k in row for k, _t, _o in PLAYER_STAT_FRACTIONS):
                rows.append(row)
        if rows:
            out[side] = {'team_ar': comp.get('name'), 'rows': rows}
    if not out:
        return None
    block = {'source': S_365, 'source_url': GAME_365_URL % game_id,
             'read_at_utc': (game or {}).get('_read_at_utc'), 'game_id': game_id,
             'types': {'goals': 27, 'assists': 26, 'shots': 3, 'minutes': 30, 'interceptions': 41,
                       'clearances': 40, 'accurate_passes': 19, 'tackles': 39},
             'rule': ('every number is the one 365 states for that player in this game; a stat it does not state '
                      'for him has no key and is never written as a zero; accurate_passes is out of passes and '
                      'tackles out of tackles_attempted; 365 publishes no blocks and none is named here')}
    block.update(out)
    return block


def player_stats_verdict(reply, game_id, home_ar, away_ar, kickoff_utc=None):
    """The player block for this fixture, or the reason there is none, with the four states kept apart.

    A failed read, a game that names other clubs, a match that has not finished and a finished match whose reply
    states no per-player numbers are four different facts. One sentence for all of them tells a reader something
    false about at least three, and a reader who cannot trust `absent` cannot trust the file.
    """
    if not isinstance(reply, dict) or reply.get('error'):
        return None, ('read_failed (365, %s): the game for this fixture could not be read, so no source states its '
                      'player numbers' % str((reply or {}).get('error'))[:160])
    game = reply.get('game')
    if not isinstance(game, dict):
        return None, 'read_failed (365): the reply carries no game object'
    home = (game.get('homeCompetitor') or {}).get('name') or ''
    away = (game.get('awayCompetitor') or {}).get('name') or ''
    home_ok, away_ok = name_close(home, home_ar), name_close(away, away_ar)
    if not (home_ok and away_ok):
        # The same rule the venue is read under: one competitor matching exactly at the row's own kickoff names the
        # same fixture, because a club cannot play two matches at the same instant. Without it a game for another
        # match would publish another match's players, which is worse than publishing none.
        if not (same_kickoff_utc(game.get('startTime'), kickoff_utc) and (home_ok or away_ok)):
            return None, ('the 365 game names %s x %s, not this fixture, so its player numbers are not published'
                          % (home, away))
    block = player_match_stats(reply, game_id)
    if block:
        return block, None
    status = str(game.get('statusText') or '').strip()
    if not game_365_is_final(reply):
        return None, ('not_played_yet: the 365 game has not finished (%s), so it states no per-player numbers'
                      % (status or 'no status text'))
    return None, 'the 365 game finished and states no per-player numbers for this match'


# The first words of every sentence `player_stats_verdict` can return. A document that carries a sentence
# starting with none of them was written by a verdict this file no longer runs, and the row it sits on is a claim
# about a check nobody performed this cycle: 31 published rows carried "the game this fixture resolved to states
# no per-player numbers (a fixture that has not been played has none)" after the four-way verdict replaced that one
# sentence, and 11 of them were matches the row itself calls finished. The list is checked against the verdict in
# tests/test_details_a_carried_reason_is_not_repeated.py, so a new branch that forgets it here fails there.
REASON_WORDING = {
    'player_stats': ('read_failed (365', 'the 365 game names ', 'not_played_yet:',
                     'the 365 game finished and states no per-player numbers',
                     'no_365_id:', 'outside_resolver_days:'),
}


def player_stats_absence_reason(mk, has_fotmob, resolver_days):
    """Why a finished match publishes no per-player numbers, in the row's own words.

    Owner 2026-12-11 (parent): every finished row with no block says why, and the sentence names the fact that
    actually stopped it. Measured on the 388 silent documents at a037590be: 354 carry a FotMob match id and the
    365 resolver excluded them by design, because FotMob was meant to carry them - so for those the reason is a
    source that is not permitted, not a resolver that skipped a day. The remaining rows split on whether the
    resolver carries any fixture for their day at all, which is a different fact from carrying one and proving
    nothing.
    """
    day = str(mk).split('|')[0]
    if has_fotmob:
        # the ban is off (parent 02:42), so the sentence may not claim one: the fact is that this build proved no 365
        # game for the fixture and no source it reads states the per-player numbers.
        return ('no_365_id: this fixture was carried by FotMob, no 365 game was proved for it, and no source this '
                'build reads states its per-player numbers')
    if day not in (resolver_days or ()):
        return ('outside_resolver_days: the id resolver carries no fixture for %s at all, so no 365 game was '
                'proved for this match and its per-player numbers were never asked for' % day)
    return ('no_365_id: the resolver read this day and proved no 365 game for this fixture, and no other '
            'source states its per-player numbers')


def reason_is_current_wording(field, reason):
    """Whether this sentence is one the current verdict for `field` can still write."""
    text = str(reason or '')
    return any(text.startswith(prefix) for prefix in REASON_WORDING.get(field, ()))


def restate_player_stats_reason(doc):
    """The player-numbers sentence for a document, from the facts the document itself carries.

    Two of the verdict's four states are settled without a read: a match the row calls finished and carries no
    numbers for, and a fixture that has not started. Those are restated here in the verdict's own words, because
    the carried sentence is being replaced for its wording, not because the fact behind it is in doubt. The other
    two name a read - its error, or the clubs the game named - and no read this cycle can support them, so they
    are not restated: the sentence goes and the next read states the true one.
    """
    if doc.get('player_stats'):
        return None
    status = str(doc.get('status') or '')
    if status == 'finished':
        return 'the 365 game finished and states no per-player numbers for this match'
    if status == 'not_started':
        return 'not_played_yet: the 365 game has not finished, so it states no per-player numbers'
    return None


RESTATERS = {'player_stats': restate_player_stats_reason}


def rederive_carried_reasons(doc):
    """Restate or drop every missing-reason on this document that the current code would not write.

    A row the centre holds, or one this build republishes without reading its source again, keeps the `absent` map
    it already had - and with it sentences written by a verdict that has since changed. The value being carried is
    the source's answer and stays; the sentence is this build's account of a check, and a check this build did not
    run is not an account it can give. So a carried sentence in an older wording is restated from the document's
    own facts where they settle it, and otherwise removed with the removal recorded in `absent_dropped`, which is
    where every other audited removal on this row already lands.

    Returns the number of reasons it touched.
    """
    absent = doc.get('absent')
    if not isinstance(absent, dict):
        return 0
    touched = 0
    for field in REASON_WORDING:
        reason = absent.get(field)
        if not reason or reason_is_current_wording(field, reason):
            continue
        restater = RESTATERS.get(field)
        restated = restater(doc) if restater else None
        if restated:
            absent[field] = restated
        else:
            gone = absent.pop(field)
            dropped = doc.get('absent_dropped')
            if not isinstance(dropped, dict):
                dropped = {}
                doc['absent_dropped'] = dropped
            dropped[field] = ('this reason was written in an older wording (%s) and this build did not read the '
                              'source again, so it is not repeated; the next read states the current one'
                              % str(gone)[:160])
        touched += 1
    return touched


DATA_AS_OF_FIELDS = ('score', 'status_365', 'venue', 'referee', 'round', 'coaches', 'form', 'h2h',
                     'stats', 'goals', 'lineups', 'player_stats', 'channel')
DATA_AS_OF_KEYS = ('read_at_utc', 'as_of', 'built_at', 'checked_at_utc', 'generated_at')


def _newest_stamp_in(block):
    """The newest read time stated anywhere inside one block, and whether a read time was declared and left null.

    The two are different facts about the block: one says it never states a time, the other says it has a field for
    the time and the field was written empty. Both leave the age unknown, and the reason a field cannot say is
    named rather than collapsed.
    """
    newest = None
    saw_null = False
    stack = [block]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            for key, value in node.items():
                if key in DATA_AS_OF_KEYS:
                    if isinstance(value, str) and len(value) >= 19:
                        if newest is None or value > newest:
                            newest = value
                    elif value is None:
                        saw_null = True
                elif isinstance(value, (dict, list)):
                    stack.append(value)
        elif isinstance(node, list):
            stack.extend(item for item in node if isinstance(item, (dict, list)))
    return newest, saw_null


# The three answers a document with no referee may give, and no fourth.
REFEREE_ABSENT_NOT_READ = 'source_not_read'
REFEREE_ABSENT_READ_NONE = 'source_read_none_named_one'


def _referee_name_is_publishable(ref):
    """Whether this block holds a name a reader may use: an Arabic one, or a Latin one from a permitted source."""
    if not isinstance(ref, dict):
        return False
    if (ref.get('name_ar') or '').strip():
        return True
    latin = (ref.get('name_latin') or '').strip()
    if not latin:
        return False
    prov = (ref.get('provenance') or {}).get('name_latin') or {}
    return bool(prov.get('source_url')) and prov.get('source_url') != 'not_permitted_source'


def say_why_a_referee_block_is_missing(doc):
    """A document the app shows with no referee says which of three things is true, never nothing.

    2026-12-12 (parent): measured on the served files at 12:54Z, 26 of the 62 fixtures inside 72 hours had an Arabic
    referee in match_center.json and a details document with no referee and `absent.referee` null - the reader was
    told nothing, not even that nobody had looked. The block was skipped by `say_why_a_block_is_missing` because it
    still carried a Latin name read off a banned host, which is a value that cannot be published.

    So: a name when there is one, `source_read_none_named_one` when every source for the field was read and none named
    a referee, and `source_not_read` when a source for the field was never read. The coverage block the same build
    writes is what decides which.
    """
    absent = doc.setdefault('absent', {})
    # 2026-12-12 19:24 (parent): `'referee' in absent` read a key holding null as a written reason. The published
    # tree carries `absent.referee: null` on 203 rows whose referee came off a banned host, so this pass returned
    # without saying anything, and coverage_lost - which asks whether the entry is truthy - counted all 203 as a
    # silent loss and refused the write. The build has not published since 12:26:50Z because of that null. The
    # question is whether a reason is written, not whether a key exists.
    if str(absent.get('referee') or '').strip():
        return 0
    if _referee_name_is_publishable(doc.get('referee')):
        return 0
    cov = (doc.get('coverage') or {}).get('referee') or {}
    if cov.get('not_read'):
        state = REFEREE_ABSENT_NOT_READ
    elif cov.get('sources'):
        state = REFEREE_ABSENT_READ_NONE
    else:
        state = REFEREE_ABSENT_NOT_READ
    absent['referee'] = state
    # the coverage entry was computed earlier in the build and said `present` off the same unusable name, so it is
    # corrected here from the same rule rather than left to disagree with the reason beside it.
    cov_doc = doc.get('coverage')
    if isinstance(cov_doc, dict):
        entry = cov_doc.get('referee') if isinstance(cov_doc.get('referee'), dict) else {}
        entry['state'] = field_state(False, state)
        entry['reason'] = state
        entry.setdefault('sources', [])
        entry.setdefault('not_read', [])
        cov_doc['referee'] = entry
    return 1


PREDICTED_NEEDS = 3


def say_why_a_block_is_missing(doc):
    """Every block this build has no value for says why, even when the reason is that nothing recorded one.

    433 of 1446 published documents carried no coach and no `absent` entry for it: a field that is missing with nothing
    said about it reads as a field that is present and empty, and a coverage number built on it is a guess wearing a
    count. The state for "no reason was recorded" is `unrecorded`, which is a defect named rather than a silence kept.

    Only blocks with no value and no reason at all are touched: a reason a source or an earlier pass wrote is left as
    it stands, because that reason is the more specific account.
    """
    absent = doc.setdefault('absent', {})
    named = 0
    for field in HAS_FIELDS:
        # the same question the coverage state asks, so a block cannot be `present` for the counter and empty for the
        # reason: `path_carries_value` read a referee block holding one unusable name as a value.
        # 2026-12-12 19:24 (parent): the same null-is-not-a-reason rule as the referee pass below. A field whose
        # `absent` entry exists but holds null says nothing, and `coverage_lost` reads it as saying nothing.
        if block_has_value(field, doc.get(field)) or str(absent.get(field) or '').strip():
            continue
        absent[field] = ('unrecorded: this build has no value at this path and no read this cycle states one, and '
                         'nothing recorded why - the absence is a defect to name, not a silence to keep')
        named += 1
    return named


def mark_predicted_lineups_absent(doc):
    """A predicted XI is stated as absent until three lineups for the same club exist.

    2026-12-14 (parent 03:08 Cairo): measured across all 1,265 shards that night - 222 clubs carry one lineup and
    none carries three (the most is two), so a derivation would answer `not_enough_lineups` for every match and
    inventing the rest is the one thing that was ruled out. The block is published with that word rather than left
    out: a field the screen cannot find is one it may draw empty.
    """
    lu = doc.get('lineups')
    if not isinstance(lu, dict):
        lu = {}
        doc['lineups'] = lu
    if isinstance(lu.get('predicted'), dict):
        return False
    lu['predicted'] = {'absent': 'not_enough_lineups',
                       'note': 'a predicted XI needs %d lineups for the same club; measured 2026-12-14: 222 clubs '
                               'carry one and none carries three' % PREDICTED_NEEDS}
    absent = doc.setdefault('absent', {})
    absent.setdefault('lineups.predicted', 'not_enough_lineups')
    return True


def stamp_data_as_of(doc):
    """When the oldest thing this document serves was read, and which fields cannot say.

    `written_at` is when the file was written, and a reader takes it for the age of what is inside it. On a row the
    centre holds, the values are the ones an earlier build read - the oldest read behind a published field was six
    days older than the file - so the document states the age of its own content, from the stamps the values
    already carry. Nothing is read to compute it.

    A field that carries a value and no stamp is named in `data_as_of_absent` with the reason it cannot say, never
    skipped: a skipped field makes the oldest real read look newer than it is, and a number that understates the
    age of the data is worse than no number at all.
    """
    oldest = None
    unstamped = {}
    for field in DATA_AS_OF_FIELDS:
        block = doc.get(field)
        if block is None or block == '' or block == [] or block == {}:
            continue
        stamp, saw_null = _newest_stamp_in(block)
        if not stamp:
            unstamped[field] = ('read_time_is_null: the block carries a value and a read time that was declared and '
                                'left empty' if saw_null else
                                'states_no_read_time: the block carries a value and states no read time at all')
            continue
        if oldest is None or stamp < oldest:
            oldest = stamp
    doc['data_as_of'] = oldest
    doc['data_as_of_absent'] = unstamped
    mark_predicted_lineups_absent(doc)
    return oldest, unstamped


def squad_rows(tb):
    """The club's own squad as the team page prints it: one row per player, each carrying that page's id.

    Deliberately not `player_entry`: that function joins a Latin string to an Arabic one and is forbidden from
    supplying anything that names a man - a position, a shirt number, a club - because a join on a name is not a
    claim about which man the row belongs to. These rows are copied off the page that printed them, and the id
    travels with the row, so nothing is joined and nothing is claimed. `name_ar_source` travels with each name for
    the same reason: 7,351 of the 11,365 names are curated and 4,014 are a machine transliteration, and the screen
    may show both but must not call the second one official.
    """
    out = []
    for p in (tb.get('players') or []):
        if not isinstance(p, dict):
            continue
        if not (p.get('name_ar') or p.get('name_latin')):
            continue
        row = {'player_id': p.get('player_id'), 'name_ar': p.get('name_ar'),
               'name_latin': p.get('name_latin'), 'name_ar_source': p.get('name_ar_source'),
               'photo': p.get('photo'), 'position': p.get('position'),
               'shirt_number': p.get('shirt_number')}
        out.append({k: v for k, v in row.items() if v not in (None, '')})
    out.sort(key=lambda r: (str(r.get('shirt_number') or '999'), str(r.get('name_latin') or '')))
    return out[:20]


def players_block(side, tb, names):
    """The team page's own stars, with the numbers that page states for each of them.

    Why the team page and not the fixture: the stars and their season numbers belong to the club and exist for a
    fixture that has not kicked off, which is when the screen is most looked at. The lineup half (who starts) is
    the lineup lane's file and is not repeated here.

    2026-12-14 (parent 03:08 Cairo): the block also carries `rows`, the club's whole squad off the same page -
    measured that night: 405 of 410 team blocks carry `players[]` and 394 carry 18 or more, 11,365 players in all
    with an id, an Arabic name, a portrait and a position. The three `stars` stay exactly as they were.
    """
    tb = tb or {}
    stars = [p for p in (tb.get('stars') or []) if p.get('name_latin')]
    rows = squad_rows(tb)
    if not stars and not rows:
        return None
    block = {'stars': [player_entry(p, names, tb) for p in stars[:3]],
             'source': S_TEAM_PAGE, 'source_url': tb.get('source_url'),
             'read_at_utc': tb.get('read_at_utc')}
    if rows:
        block['rows'] = rows
        block['rows_count'] = len(rows)
        block['rows_source'] = S_TEAM_PAGE
    return block


REF_STALE_ABSENT = 'the reading behind this name carries no time, so its age is not stated'


def _hours_between(stamp, read):
    """Hours from `read` to `stamp`, both written as 'YYYY-mm-ddTHH:MM:SSZ'. None when either will not parse."""
    try:
        a = time.strptime(str(read)[:19], '%Y-%m-%dT%H:%M:%S')
        b = time.strptime(str(stamp)[:19], '%Y-%m-%dT%H:%M:%S')
    except (ValueError, TypeError):
        return None
    return (time.mktime(b) - time.mktime(a)) / 3600.0


def a_header_date_is_not_a_read_time(doc, header, published_at):
    """Take a file's build date off a block that is presenting it as the day its page was read.

    `ys_match_page.json` was written once with an `ingested_at`, and builds before 2026-12-11 stamped that header on
    every referee and ground they drew out of the file - so 21 published blocks said 2026-12-05 and 102 said
    2026-12-07 for pages read on other days. The stamp is gone from the code, but the blocks it wrote are still in
    the published files, and a carried block is never rebuilt, so the wrong date would stand forever.

    It is not this build's to replace: nobody knows when that page was read, and a made-up date is the defect, not
    the cure. The read time comes off and the block says where it came from instead - the published document, when
    it was written, and that this cycle did not read it. A block whose stamp is a real read time is left alone.

    Returns the names of the blocks that were changed.
    """
    if not header:
        return []
    changed = []
    for name in ('referee', 'venue'):
        blk = doc.get(name)
        if not isinstance(blk, dict):
            continue
        hit = False
        prov = blk.get('provenance')
        if isinstance(prov, dict):
            for entry in prov.values():
                if isinstance(entry, dict) and entry.get('read_at_utc') == header:
                    entry.pop('read_at_utc', None)
                    hit = True
        for entry in (blk.get('sources') or []):
            if isinstance(entry, dict) and entry.get('read_at_utc') == header:
                entry.pop('read_at_utc', None)
                hit = True
        if hit:
            blk['inherited_from'] = {
                'file': 'match_details/index.json',
                'published_at': published_at,
                'note': 'block carried over from the published document; not read in this cycle'}
            changed.append(name)
    return changed


def a_referee_with_no_arabic_name_says_why(doc, centre_row=None):
    """A published referee block that carries a Latin name and no Arabic one has to say why, at its own path.

    Three documents were serving `name_latin` with `name_ar: null` and nothing anywhere in the file to say whether
    the page states the name in Latin only or nobody ever opened a page - 246 of the 249 blocks without an Arabic
    name already carried that sentence, so the three were an omission, not a rule. The sentence is written from
    what the block's own provenance says, and only where no other record has already answered the question.

    Returns the number of blocks it wrote a reason on.
    """
    def _reason_for_no_name(blk):
        """A sentence naming the read behind the absence, or `not_read_this_cycle` when nothing was read.

        Owner rule 2026-12-12 (parent): `checked_absent` means a source was read and did not carry the name. An
        absence with no read behind it is `not_read_this_cycle`, and the two are never merged - a reason that
        claims a read nobody made is the defect this vocabulary exists to prevent.
        """
        prov = (blk or {}).get('provenance') or {}
        for k in ('name_latin', 'name_ar'):
            p = prov.get(k) or {}
            if p.get('source_url') and p.get('read_at_utc'):
                return ('no_source_states_a_name_for_this_referee: %s was read at %s and named no referee in Arabic'
                        % (p.get('source') or 'a page', p['read_at_utc']))
        cprov = (centre_row or {}).get('referee_ar_provenance') or {}
        if cprov.get('source_url') and cprov.get('read_at_utc'):
            return ('no_source_states_a_name_for_this_referee: %s was read at %s and named no referee in Arabic'
                    % (cprov.get('source') or 'a page', cprov['read_at_utc']))
        return 'not_read_this_cycle'

    blk = doc.get('referee')
    if not isinstance(blk, dict):
        # A block that is not there at all is the same question one step further out: the row publishes no referee,
        # so the document has to say why. Owner rule 2026-12-12: a field that stops being published without a
        # written reason is read by the coverage guard as a fact lost, and it refused the whole write over it. What
        # it says is the read it has, not a read it wishes it had.
        absent = doc.get('absent')
        if not isinstance(absent, dict):
            absent = doc['absent'] = {}
        if 'referee' not in absent:
            absent['referee'] = _reason_for_no_name(None)
            return 1
        return 0
    if (blk.get('name_ar') or '').strip():
        return 0
    if not (blk.get('name_latin') or '').strip():
        # neither script carries a name: the block is there and empty, and the reason belongs on the row - the read
        # behind it if there is one, `not_read_this_cycle` if there is not
        absent = doc.get('absent')
        if not isinstance(absent, dict):
            absent = doc['absent'] = {}
        if 'referee' not in absent and not (blk.get('name_ar_absent') or '').strip():
            blk['name_ar_absent'] = _reason_for_no_name(blk)
            absent['referee'] = blk['name_ar_absent']
            return 1
        return 0
    if (blk.get('name_ar_absent') or '').strip():
        # The block already says why it has no Arabic, and the row has to carry that sentence too: the coverage
        # guard reads the row's `absent`, not the block's note. Measured on 2026-12-12: 208 rows whose referee name
        # was retired by the transliteration rule kept `named_in_latin_only` on the block, the row said nothing, and
        # the guard read all 208 as facts lost with no account and refused the whole write.
        absent = doc.get('absent')
        if not isinstance(absent, dict):
            absent = doc['absent'] = {}
        if not any(k == 'referee' or str(k).startswith('referee.') for k in absent):
            absent['referee'] = blk['name_ar_absent']
            return 1
        return 0
    absent = doc.get('absent')
    if isinstance(absent, dict) and any(k == 'referee' or str(k).startswith('referee.') for k in absent):
        return 0
    # The sentence names what actually happened, not a category. "The source states it in Latin only" and "the
    # source states Arabic and it was not translated" are different facts, and a reader who gets the same words
    # for both learns nothing. This build only ever sees the first case here - the block carries a Latin name and
    # no Arabic one - so the reason says which page stated the Latin name and when it was read.
    src = (blk.get('provenance') or {}).get('name_latin') or {}
    who = str(src.get('source') or '').strip()
    when = src.get('read_at_utc')
    if who and when:
        blk['name_ar_absent'] = ('%s states this referee in Latin script only, read %s; no Arabic name is invented'
                                 % (who, when))
    elif who:
        blk['name_ar_absent'] = ('%s states this referee in Latin script only and records no read time; '
                                 'no Arabic name is invented' % who)
    else:
        blk['name_ar_absent'] = ('this block states the referee in Latin script only and records no page behind '
                                 'it; no Arabic name is invented')
    return 1


def settle_referee_reading(doc, stamp=None):
    """A referee name read in an earlier cycle says how old its reading is (parent 2026-12-10).

    The centre stopped carrying the Arabic referee, so this document is the only place a screen can read it. A name
    carried from an earlier build must not arrive looking like a fact read for this one: `stale_reading` is true when
    the read behind the name is older than this build, and `read_age_hours` is how much older, taken from
    `provenance.name_ar.read_at_utc`. A name with no read time gets no age at all - the absence says why, because an
    invented number beside a real name is the same defect in a different field.

    Returns the state written: 'fresh', 'stale_reading', 'no_read_time' or 'no_name'.
    """
    blk = doc.get('referee')
    if not isinstance(blk, dict) or not (blk.get('name_ar') or '').strip():
        return 'no_name'
    prov = blk.get('provenance') if isinstance(blk.get('provenance'), dict) else {}
    entry = prov.get('name_ar') if isinstance(prov.get('name_ar'), dict) else {}
    read = entry.get('read_at_utc')
    if not read:
        for src in (blk.get('sources') or []):
            if isinstance(src, dict) and src.get('read_at_utc'):
                read = src['read_at_utc']
                break
    absent = doc.get('absent') if isinstance(doc.get('absent'), dict) else None
    if not read:
        blk.pop('stale_reading', None)
        blk.pop('read_age_hours', None)
        if absent is not None:
            absent['referee.read_age_hours'] = REF_STALE_ABSENT
        return 'no_read_time'
    if absent is not None:
        absent.pop('referee.read_age_hours', None)
    age = _hours_between(stamp, read) if stamp else None
    if age is None:
        blk['stale_reading'] = True
        blk.pop('read_age_hours', None)
        return 'stale_reading'
    if age < 0:
        age = 0.0
    blk['stale_reading'] = age > 0
    blk['read_age_hours'] = round(age, 1)
    return 'stale_reading' if age > 0 else 'fresh'


_goals_off_squad = {'rows': 0, 'docs': 0}

GOAL_OFF_SQUAD_REASON = 'player_not_in_squad'


def _squad_names(side):
    out = set()
    for row in (side or {}).get('rows') or []:
        if isinstance(row, dict):
            for key in ('name_ar', 'player_ar', 'name', 'player'):
                v = row.get(key)
                if isinstance(v, str) and v.strip():
                    out.add(v.strip())
        elif isinstance(row, str) and row.strip():
            out.add(row.strip())
    return out


def drop_goals_named_outside_the_squad(doc):
    """A goal whose scorer is in neither squad is published by its team, and says why.

    No third state: a name that the document's own `players` lists cannot account for is not published as a name.
    The row keeps its shape - the meaning travels in player_ar ("هدف <team>") and in player_absent_reason - so a
    reader can tell a fallback from a name.
    """
    goals = doc.get('goals') or []
    players = doc.get('players') or {}
    if not goals or not isinstance(players, dict):
        return []
    home, away = _squad_names(players.get('home')), _squad_names(players.get('away'))
    if not home and not away:
        return []
    team_ar = {'home': (doc.get('home_ar') or 'صاحب الأرض'), 'away': (doc.get('away_ar') or 'الضيف')}
    moved = []
    for g in goals:
        name = (g.get('player_ar') or '').strip()
        if not name or name.startswith('هدف '):
            continue
        side = 'away' if g.get('team') == 'away' else 'home'
        if name in (away if side == 'away' else home):
            continue
        g['player_ar'] = 'هدف %s' % team_ar[side]
        g['player_absent_reason'] = GOAL_OFF_SQUAD_REASON
        g['player_was'] = name
        moved.append((g.get('minute'), side, name))
    if moved:
        doc.setdefault('counts', {})['goals_player_not_in_squad'] = len(moved)
    return moved


def hold_rows_with_contradictions(docs, index_rows, rows):
    """Rows this build would write with a contradictory cell keep the version already published.

    Owner rule 2026-12-12 (parent): one bad cell must not stop the whole feed. A label written on a coach cell
    that held no name tripped the `not_probed on a probed row` guard, the builder refused the whole write, and the
    served feed stood still while every other lane published. The rows are held and named instead - not written
    this cycle, not claimed by the index - so the path that produced them is still fixed rather than reclassified,
    and the freshness gate on the served file is what reports a run that held everything.
    """
    held = sorted(mk for mk in rows if mk in docs or mk in index_rows)
    for mk in held:
        docs.pop(mk, None)
        index_rows.pop(mk, None)
    return held


def main():
    write = '--write' in sys.argv
    limit = None
    only = None
    # The read phase's clock starts here, before any page is fetched: a source that goes slow stops being read at
    # the budget instead of running until the job is killed with nothing published.
    read_deadline_start()
    for i, a in enumerate(sys.argv):
        if a == '--limit':
            limit = int(sys.argv[i + 1])
        if a == '--only-match':
            only = sys.argv[i + 1]
        if a == '--rebuild-keys':
            REBUILD_KEYS.update(load_rebuild_keys(sys.argv[i + 1]))

    # --write with --only-match looks like "rebuild one row" and is not. The index
    # is computed over every fixture, so one row rebuilt still rewrites the index for all of them and drops what
    # this run did not read. Measured on 771a0a86: venue present 424 -> 420, referee 374 -> 370, and 8 rows left
    # saying "no written reason". Refused unless the caller says it means to rewrite the whole index.
    if only and write and '--i-know-this-rebuilds-the-index' not in sys.argv:
        print('REFUSED --write with --only-match: the index covers every fixture, so rebuilding one row rewrites '
              'the index for all of them and drops facts this run never read (measured 2026-12-08T05:44Z: venue '
              'present 424 -> 420, referee 374 -> 370, 8 rows "no written reason"). Run without --write to inspect '
              'one row, or add --i-know-this-rebuilds-the-index if you mean to rewrite the whole index.')
        return 3

    if REBUILD_KEYS:
        print('--rebuild-keys: %d key(s) forced through the refresh window this run' % len(REBUILD_KEYS))

    center = load('match_center.json') or {}
    # the proved corrections, read once: the same file and the same reader the centre uses
    _CORRECTIONS = score_corrections.load()
    rows = center.get('matches') or []
    CENTRE_READ.update({'source': 'match_center.json',
                        'read_at': center.get('updated_at') or center.get('generated_utc'),
                        'rows': len(rows)})
    venue_ref = (load('data/match_venue_ref.json') or {}).get('matches') or {}
    fg_pages = (load('data/filgoal_match_pages.json') or {}).get('matches') or {}
    # The Egyptian FA's own appointment for a match, when it has published one for that day. Read by
    # scripts/fetch_efa_referees.py, which writes the article url and its read time beside every crew it places.
    efa_assignments = (load('data/efa_referee_appointments.json') or {}).get('by_match_key') or {}
    h2h = {v['match_key']: v for v in (load('match_h2h.json') or {}).get('fixtures') or [] if v.get('match_key')}
    # the meetings whose competition name match_h2h.json removed by evidence: the carry must not restore it
    h2h_names_dropped = {(m.get('utc'), m.get('home_ar'), m.get('away_ar'))
                         for v in h2h.values() for m in (v.get('matches') or [])
                         if m.get('league_ar_dropped') and not m.get('league_ar')}
    # the page's own head-to-head block, published by the lineup lane for every fixture it read (2026-12-07)
    page_h2h_doc = load('data/fotmob_page_h2h.json')
    page_h2h = (page_h2h_doc or {}).get('matches') or {}
    stats = {v['match_key']: v for v in (load('match_stats.json') or {}).get('matches') or []}
    lineups_by_key = {}
    for _fx in (load(S_LINEUPS_FILE) or {}).get('fixtures') or []:
        _ident = lineup_identity_from_key(_fx.get('match_key'))
        if _ident:
            lineups_by_key[_ident] = _fx
    # the competition tables and the crosswalk that ties a table row to a side by the source's own competitor id;
    # the names map is built once so a row can say when another competition's table carries the same club name
    _standings_doc = load('competition_standings.json') or {}
    standings = _standings_doc.get('competitions') or {}
    standings_ties = {}
    for _t in (load('data/club_ties_365.json') or {}).get('ties') or []:
        _cid, _tid = str(_t.get('c365_competitor_id') or ''), _t.get('centre_team_id')
        if _cid and _tid is not None:
            standings_ties[_cid] = str(_tid)
    scorers_doc = load('competition_scorers.json') or {}
    events_doc = load('match_events.json') or {}
    standings_names = {}
    for _comp_name, _comp in standings.items():
        for _tbl in (_comp.get('tables') or []):
            for _r in (_tbl.get('rows') or []):
                _k = club_name_key.key(_r.get('name_ar'))
                if _k:
                    standings_names.setdefault(_k, set()).add(_comp_name)
    events = {v['match_key']: v for v in (load('match_events.json') or {}).get('matches') or []}
    stats_id_flags_doc = load('data/stats_id_flags.json') or {}
    stats_id_flags = stats_id_flags_doc.get('matches') or {}
    # The map is the proof, not a placeholder. An id is verified when the map read
    # that page and it carried this fixture's two teams and kickoff, and the document cites that same id. The
    # audit's classes are the second half: unconfirmed_name and a missing map id are not proof either.
    fotmob_map_doc = load('data/fotmob_match_ids.json') or {}
    fotmob_map = fotmob_map_doc.get('ids') or {}
    _fixes_filled = merge_id_fixes(fotmob_map, load(ID_FIXES_FILE))
    if _fixes_filled:
        print('id map: %d id(s) filled from %s' % (_fixes_filled, ID_FIXES_FILE))
    resolved_now, id_unresolved = 0, {}
    # a page that carries both of this fixture's teams but a round-wide placeholder date is not proof:
    # the teams say which match it is, the date says nothing about when this fixture kicks off
    fotmob_placeholder = fotmob_map_doc.get('team_match_date_placeholder') or {}
    # The ysscores urls were fetched and read one by one; this file is the record of
    # what each page said, so a citation is proven by a read rather than by having been built from an id.
    ys_reads_doc = load('data/ys_citation_reads.json') or {}
    ys_reads = {}
    for _g in (ys_reads_doc.get('groups') or {}).values():
        for _p in _g.get('pages') or []:
            if _p.get('url'):
                ys_reads[_p['url']] = dict(_p, read_at_utc=ys_reads_doc.get('read_at_utc'))
    cited_audit = (load('data/fotmob_cited_ids.json') or {}).get('fixtures') or {}
    ys_doc = load('ys_match_page.json') or {}
    ys_pages = ys_doc.get('pages') or {}
    # 2026-12-11 (parent): the file's own age, for `source_stamps` and nothing else. `ingested_at` still says
    # 2026-12-05 while every page in the file was read on 2026-12-10, so it is not the time anything inside it
    # was read. Each page carries the `read_at_utc` the lane wrote when it opened it, and that is the witness.
    ys_generated_at = ys_doc.get('generated_at')
    # The channel lane GETs the same match page every cycle and keeps what it read, with the page's url and the
    # read time on the row. ys_match_page.json is derived from that lane once and stops at the day it was built,
    # so a page the lane opened this morning is not in it. A row is a read, not a summary of one: it can fill a
    # referee the frozen file has never seen.
    ys_layer = {r['match_key']: r for r in ((load('channel_ys_layer.json') or {}).get('matches') or [])
                if r.get('match_key')}
    probe_pages = (load('data/ys_probe_pages.json') or {}).get('pages') or {}
    live = {r['match_key']: r for r in (load('match_live.json') or {}).get('rows') or [] if r.get('match_key')}
    # Every broadcast the match carries, one element per satellite line, built by the satellite lane. Read here so
    # the document is the one file a screen needs (owner 2026-12-11 via parent).
    _sat_doc = load('match_satellite_verified.json') or {}
    sat_broadcasts = {m['match_key']: m for m in _sat_doc.get('matches') or [] if m.get('match_key')}
    _sat_stamp = _sat_doc.get('frequencies_updated_at') or _sat_doc.get('generated_at')
    # 2026-12-07 03:53Z: key_map is alias -> the row's current key, and the current key is the one the app
    # computes. It used to be reversed here because the centre's key was the target; it is not any more.
    stats_key_map = dict((load('match_stats.json') or {}).get('key_map') or {})
    coach_photos = (load('data/coach_photos.json') or {}).get('teams') or {}
    team_blocks, team_blocks_unread = team_blocks_map(load('team_blocks_index.json'))
    if team_blocks_unread:
        print('%d team block(s) the index names could not be read this cycle: %s'
              % (len(team_blocks_unread), ', '.join(u['team_id'] for u in team_blocks_unread[:10])))
    if write:
        # the record belongs to a run that writes; a dry run must not leave one behind
        write_team_blocks_unread(team_blocks_unread)
    club_profile = (load('club_profile/index.json') or {}).get('teams') or {}
    team_crests = {}
    for _c in (load('team_crests.json') or {}).get('teams') or []:
        if _c.get('ys_team_id') is not None:
            team_crests[str(_c['ys_team_id'])] = _c
    _pn = (load('player_names_ar.json') or {}).get('names') or {}
    _pn_norm = {}
    for _k, _v in _pn.items():
        _n = norm(_k)
        if _n:
            _pn_norm.setdefault(_n, []).append(_v)
    # 2026-12-11 (parent): the athlete id is the join. The map carries `athlete_id` on 4,290 of its 4,291 entries, and
    # the team page states the same id on the row, so a star row can be matched on the id it already carries instead
    # of on a display name that two men share. Indexed here rather than in the caller so every reader of this map
    # gets the same one.
    _pn_id = {}
    for _v in _pn.values():
        if isinstance(_v, dict) and _v.get('athlete_id') is not None:
            _pn_id.setdefault(str(_v['athlete_id']), _v)
    player_names_ar = (_pn, {k: v[0] for k, v in _pn_norm.items() if len(v) == 1}, _pn_id)
    lineups = {}
    ldir = os.path.join(ROOT, 'lineups')
    if os.path.isdir(ldir):
        for fn in os.listdir(ldir):
            if fn.endswith('.json'):
                d = load(os.path.join('lineups', fn))
                if d and d.get('match_key'):
                    lineups[d['match_key']] = d

    _prev_index_doc = load(INDEX) or {}
    prev_index = _prev_index_doc.get('matches') or {}
    g365 = load_365_ids()
    # 2026-12-11 (parent): the days the resolver carries a fixture for at all, proved or not. A finished match with
    # no id on a day the resolver never looked at and one on a day it read and proved nothing are two different
    # facts, and the reason a row publishes now says which one it is.
    g365_days = {str(k).split('|')[0] for k in ((load(G365_FILE) or {}).get('fixtures') or {})}
    unread = 0
    not_probed_on_probed = 0
    coach_photo_only = 0
    probed_unread_built = 0
    probed_unread_repaired = 0
    probed_unread_rows = set()
    probed_unread_carried = 0
    stamps_dropped_from_stops = 0
    stamps_dropped_from_absent = 0
    stamps_dropped_from_docs = 0
    provenance_id_reads = 0
    stop_names_rejected = 0
    stops_cleared = 0
    reasons_tokenised = 0
    star_portraits_attached = 0
    star_rows_from_365 = 0
    # 2026-12-11 (parent 11:58Z): `centre` here was a NameError - the file loads `center` at the top of this
    # function, and bb62188e was cut on a base where the local was spelled the other way. Nothing caught it because
    # the module imports fine and only the build path evaluates this line.
    _centre_by_key = {r.get('match_key'): r for r in (center.get('matches') or []) if isinstance(r, dict)}
    unwitnessed_refused = 0
    probed_unread_examples = []
    unread_indexed = 0
    postponed_indexed = 0
    refresh_in_window = 0
    refresh_attempted = 0
    refresh_read = 0
    refresh_changed = 0
    refreshed_keys = set()
    # the last-90-minutes window: rows it covered, reads it issued, and reads that found a value the row did not
    # have. A window that reads rows and never finds anything for a week is a window that should be removed, and
    # these three numbers are the only way to know which it is.
    final_rows = 0
    final_changed = 0
    final_keys = set()
    id_proved_unread = []
    docs, index_rows, publication = {}, {}, {}
    stopped_rows = []
    # 2026-12-11 (parent 14:00Z): a stop-loss that says "I stopped this row" and not what it could not
    # restate costs an hour every time it fires - it cost one on the fixture today, where the row key was
    # printed and the field was not, so the guard could not say what it refused. The field goes beside the key.
    stopped_fields = {}
    conflicts_total = 0
    # form is computed from the centre, so the results index is built once here and every row looks its team up.
    form_index, form_seen = form_centre_material(rows)
    # the past results the centre does not hold: read once, used by every row. A missing file leaves this empty and
    # the build falls back to the centre alone, which is what it did before the file existed.
    form_archive, form_archive_meta = load_team_results()
    ys_365_teams = load_ys_365_teams()
    _form_computed_at = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())

    # the read queue follows the kickoff, not the file order (see read_order)
    _read_now = time.time()
    for rec in read_order(rows, _read_now):
        mk = rec['match_key']
        if only and mk != only:
            continue
        if limit and len(docs) >= limit:
            break
        comp_raw = rec.get('competition_ar')
        comp = competition_label(comp_raw)
        pub = publication.setdefault(comp, {})
        lu_key, lu = pick_keyed(lineups, rec)
        vr_key, vr = pick_keyed(venue_ref, rec)
        fg_key, fg = pick_keyed(fg_pages, rec)
        # The error entry is what says WHY nothing was read for this fixture -
        # no page names either club, or a page exists for another fixture of one of them - so it is kept before
        # the line below clears it, and only the reason is read from it. Without this every unread row that has
        # an error entry reported `no_page_for_fixture`: 79 of the 134 on the 12:27 build.
        fg_reason = fg if isinstance(fg, dict) else {}
        if fg.get('error'):
            fg = {}
        ymid, yp = ys_page_for_details(rec, ys_pages, pick(live, rec).get('ys_match_id'))
        pr_key, pr = pick_keyed(probe_pages, rec)
        foreign = []
        fg, mismatch = drop_foreign(rec, S_FILGOAL, fg_key, fg)
        if mismatch:
            foreign.append(mismatch)
        vr, mismatch = drop_foreign(rec, 'data/match_venue_ref.json', vr_key, vr)
        if mismatch:
            foreign.append(mismatch)
        pr, mismatch = drop_foreign(rec, S_YS, pr_key, pr)
        if mismatch:
            foreign.append(mismatch)
        if not yp and pr:
            ymid = ymid or str(pr.get('ys_match_id') or '')
            yp = {'venue': pr.get('venue_ar'), 'referee': pr.get('referee_ar'),
                  'round': pr.get('round_ar')}
        # The witness is the page's own read time, and there is no fallback to the file's header: a value stamped
        # with the day the file was built says it was read on a day nobody read it. A page that states no read
        # time publishes its value with no time, and `data_as_of_absent` names the block rather than this build
        # borrowing a date for it.
        ys_read_here = yp.get('read_at_utc') or (pr.get('read_at_utc') if pr else None)
        ys_read_url = yp.get('read_url') or (pr.get('source_url') if pr else None)
        if not ys_read_url and ymid:
            ys_read_url = 'https://www.ysscores.com/ar/match/%s/x' % ymid
        # `probed` is a fact about the fixture, not about this cycle. Reading it from
        # this cycle's fetches alone made a row flip to not_probed when a page simply was not re-read, and it labelled
        # absent fields not_probed on rows that carried data from the centre row and the team pages, none of which
        # are in this expression. A page read once has been read, so the fact is carried forward and never lost.
        # A fixture whose 365 game id or FotMob match id the resolver has already
        # proved has a page this builder reads below (fill_from_365, match_page), so it has something to read
        # even when no page for it has been read yet. Without this it fell into `unread` and was never indexed:
        # the row sat on the card with an empty screen behind it while the id to read was on disk all along.
        probed_now = bool(lu or vr or yp or fg or pr)
        prev_row = pick(prev_index, rec) or {}
        probed = probed_now or bool(prev_row.get('probed'))
        # Why this row was not read, when it was not: outside the window this build reads, or the read budget ran
        # out before it got here. `not_probed` alone cannot tell a reader which, and the difference decides whether
        # anyone has to look again.
        _unread_why = 'not_probed'
        if not probed:
            if not in_read_window(rec, _read_now):
                _unread_why = 'outside_read_window'
            elif read_budget_spent():
                _unread_why = 'read_budget_exhausted'
        # The index's population is the fixtures something has been read for. A fixture
        # with nothing read at all is not indexed here, because the gate measures publication per indexed record
        # and an entry whose every field is not_probed only dilutes that measure. Growing the population is a
        # decision for the not something to slip into a key-move commit; an entry that already exists keeps
        # being rebuilt, so nothing that was published disappears.
        # Resolve an id only for a fixture this build is about to read and that has
        # none, only inside the served window, and only when nothing has been read for it yet. The resolve is
        # cached in the map, so the next cycle asks the same question once and not again.
        if (not proved_id(fotmob_map.get(mk)) and not prev_row and not (lu or vr or yp or fg or pr)
                and in_resolve_window(rec)):
            _res = resolve_id(rec, fotmob_map)
            if proved_id(fotmob_map.get(mk)):
                resolved_now += 1
            else:
                id_unresolved[mk] = _res.get('status') or 'unresolved'
        # a fixture nothing has been read for is the one case where this build has no page at all, so the pages
        # about this match are read here, before the row is dropped as unread (see first_read_attempt).
        # A row this build wrote only to put the fixture in the population is
        # not a previous read, and it must not start one either. `index_only` keeps the row in the population and
        # keeps every read decision exactly where it was; unfreezing these fixtures is a separate change.
        # A row inside its kickoff window is read again, on the 45-minute rule, instead of standing on the one read
        # it got when nothing had been read for it. The page comes back in the shape the cached probe pages have, so
        # it replaces `pr` for this cycle and nothing else about the build changes; an attempt that comes back empty
        # leaves `pr` as it was, because an empty read is not a value and must not delete one.
        if in_refresh_window(rec):
            refresh_in_window += 1
        # 2026-12-12 15:58 Cairo: `probed` was the gate on both read questions and it is neither of them. It says a
        # page was once fetched for this fixture; it does not say the row was ever read. Measured on the served index
        # of 12:26:50Z (1063 rows): 52 carry a `last_read_at` and no probe, so the first-read branch refused them
        # (they have a read) and the refresh branch refused them (`probed` is false) - 19 of them inside the +/-6h
        # window, never read again in their life. Another 310 carry a probe and no read, and only the ones that
        # happened to fall inside the window were ever read. The two questions are independent: has this row been
        # read, and is a re-read due. Neither one is `probed`.
        _due, _read_here = read_decisions(rec, prev_row)
        _final = False
        if not _due and final_read_due(rec, prev_row):
            _due = True
            _final = True
            final_rows += 1
            final_keys.add(mk)
        if _due:
            _refresh = first_read_attempt(rec, g365, fotmob_map, mk)
            refresh_attempted += 1
            if _refresh and _refresh.get('page'):
                pr = _refresh['page']
                pr_key = mk
                refresh_read += 1
                refreshed_keys.add(mk)
        _prev_read = bool(prev_row) and not prev_row.get('index_only')
        attempt = first_read_attempt(rec, g365, fotmob_map, mk) if _read_here else None
        if _read_here:
            if attempt is None and not verified_cached_ys_page(rec, yp, ymid):
                unread += 1
                # Proving an id and then not reading it is the defect this
                # counter exists for. `proven_id_readable` is the predicate that says the fixture had a page to
                # read; if the attempt still came back empty, the id was proved and the read failed, and that is
                # a named loss, not an unread fixture. It is counted here and printed, so the next audit reads a
                # number instead of re-deriving the case.
                if id_proved_but_unread(rec, g365, fotmob_map, mk, attempt):
                    id_proved_unread.append(mk)
                if is_postponed_without_time(rec):
                    # the fixture states its own state: publish it with the centre's date and no clock, rather
                    # than filing it under "postponed and no new date has been announced" where no page exists
                    _pd, _pr = postponed_row(rec, comp)
                    docs[mk] = _pd
                    index_rows[mk] = _pr
                    postponed_indexed += 1
                elif rec.get('followed'):
                    # A page proved for this fixture and still not read is a fact the row can state, and it used
                    # to be dropped here: `first_read_attempt` came back empty, the refusal it held went no
                    # further, and `unread_reason_code` fell through to `reason_not_recorded` - "the read did not
                    # record why" - on a row where this build knew exactly why. Measured at 972e6b1c7: 17 rows
                    # said `reason_not_recorded`, and 2 carried a verified FotMob page id whose stated kickoff is
                    # the row's own (2026-12-10|13:00|ys:6585|ys:1068865 is Spain U17 x Senegal U17, page
                    # 1000024851, refused by `match_page` as a source the owner excludes). A refusal the reader
                    # did record still wins, so a filgoal error entry is never overwritten by this.
                    if not (isinstance(fg_reason, dict) and fg_reason.get('error')) \
                            and id_proved_but_unread(rec, g365, fotmob_map, mk, attempt):
                        fg_reason = {'proved_page_not_read': True}
                    _nd, _nr = unread_followed_row(rec, comp, fg_reason, (center or {}).get('updated_at'))
                    if fill_referee_from_the_live_layer(_nd, ys_layer.get(mk), mk):
                        # the index says the same thing the document does: the field is there, so it is not
                        # also listed as a block nothing was probed for
                        _nr['has']['referee'] = True
                        (_nr.get('absent') or {}).pop('referee', None)
                    docs[mk] = _nd
                    index_rows[mk] = _nr
                    unread_indexed += 1
                continue
            # a page about this match has now been read, so the row is not an unread fixture and its absent
            # fields say probed_empty (the page was read and did not carry it), never not_probed
            probed = True
            probed_now = True

        doc = {'schema': 'match-details/2', 'match_key': mk, 'kickoff_utc': rec.get('kickoff_utc'),
               'competition_ar': comp,
               'competition_full_ar': competition_label(rec.get('competition_full_ar')),
               'home_ar': rec.get('home_ar'), 'away_ar': rec.get('away_ar'),
               'status': rec.get('status'), 'score': rec.get('score'),
               'absent': {}, 'conflicts': [], 'renderings': []}
        if attempt:
            # the row says how it got its first read, so the next audit reads it off the row instead of guessing
            # from a count. This is not a stamp that stands in for a read: each url and read time is beside it.
            doc['first_read'] = {'reads': attempt['reads'],
                                 'why': 'no page had been read for this fixture and the lineup index is not a read, '
                                        'so the pages about this match were read before the row was dropped as unread'}

        note_ys_attendance_absence(doc, rec, yp, ymid)

        # ---- competition and round: filgoal states both in one header
        fg_comp, fg_round = round_from_filgoal(fg.get('competition_round_ar'))
        if fg_round:
            doc['round'] = {'value': fg_round, **pv(S_FILGOAL, fg.get('source_url'), fg.get('read_at_utc'))}
        elif yp.get('round'):
            doc['round'] = {'value': yp['round'], **pv(S_YS, ys_read_url, ys_read_here)}
        elif rec.get('round_ar'):
            doc['round'] = {'value': rec['round_ar'], **pv(S_CENTRE, None, center.get('updated_at'),
                                                           note='the page this round came from is not recorded in the centre')}

        # A round the centre has withdrawn is not served from this file either, whichever branch filled it.
        follow_the_centres_round_withdrawal(doc, rec)
        # The round was published from the first source that had it and the
        # other two were never compared. A round the sources disagree on is now on the row instead of nowhere.
        if doc.get('round'):
            note_conflict(doc, 'round', doc['round'], [
                {'value': fg_round, 'source': S_FILGOAL, 'source_url': fg.get('source_url'),
                 'read_at_utc': fg.get('read_at_utc')},
                {'value': yp.get('round'), 'source': S_YS,
                 'source_url': ys_read_url, 'read_at_utc': ys_read_here},
                {'value': rec.get('round_ar'), 'source': S_CENTRE, 'read_at_utc': center.get('updated_at'),
                 'note': 'the page this round came from is not recorded in the centre'}],
                same=same_round)
        # the comparison is a matching question, so it reads the raw centre string, never the display name
        if fg_comp and comp_raw and not same_competition(fg_comp, comp_raw):
            doc['conflicts'].append({'field': 'competition_ar', 'values': [
                {'value': comp_raw, 'source': S_CENTRE, 'read_at_utc': center.get('updated_at')},
                {'value': fg_comp, 'source': S_FILGOAL, 'source_url': fg.get('source_url'),
                 'read_at_utc': fg.get('read_at_utc')}]})
        elif fg_comp and comp_raw and fg_comp != comp_raw:
            doc['renderings'].append({'field': 'competition_ar', 'values': [
                {'value': comp_raw, 'source': S_CENTRE},
                {'value': fg_comp, 'source': S_FILGOAL, 'source_url': fg.get('source_url')}]})

        # ---- venue
        venue = build_venue(rec, lu, vr, fg, pr)
        if not venue and rec.get('stadium_ar_absent') == 'not_published' and (prev_row or {}).get('venue'):
            # the centre withdrew a stadium name it had built by rule, and no source states a ground this cycle:
            # there is no block to publish. The state is recorded at the block's own path so the row publishes
            # instead of freezing on the copy that still carried the withdrawn name.
            doc.setdefault('absent', {})['venue'] = 'not_published'
        if venue:
            doc['venue'] = venue
            fm_ar = (lu.get('venue') or vr or {}).get('name_ar') or (lu.get('venue') or vr or {}).get('stadium_ar')
            fm_ar_src = (lu.get('venue') or vr or {}).get('name_ar_source') or (lu.get('venue') or vr or {}).get('stadium_ar_source')
            if fg.get('venue_ar') and fm_ar and not same_name(fg['venue_ar'], fm_ar) and fm_ar_src == 'generated':
                doc['renderings'].append({'field': 'venue.name_ar', 'values': [
                    {'value': fm_ar, 'name_ar_source': 'generated', 'source': S_FOTMOB_MATCH,
                     'source_url': lu.get('source_url') or vr.get('source_url'),
                     'read_at_utc': lu.get('read_at_utc') or vr.get('read_at_utc')},
                    {'value': fg['venue_ar'], 'name_ar_source': 'source', 'source': S_FILGOAL,
                     'source_url': fg.get('source_url'), 'read_at_utc': fg.get('read_at_utc')}]})
            elif fg.get('venue_ar') and fm_ar and not same_name(fg['venue_ar'], fm_ar):
                doc['conflicts'].append({'field': 'venue.name_ar', 'values': [
                    {'value': fm_ar, 'name_ar_source': (lu.get('venue') or vr or {}).get('name_ar_source') or (lu.get('venue') or vr or {}).get('stadium_ar_source'),
                     'source': S_FOTMOB_MATCH, 'source_url': lu.get('source_url') or vr.get('source_url'),
                     'read_at_utc': lu.get('read_at_utc') or vr.get('read_at_utc')},
                    {'value': fg['venue_ar'], 'name_ar_source': 'source', 'source': S_FILGOAL,
                     'source_url': fg.get('source_url'), 'read_at_utc': fg.get('read_at_utc')}]})

        # The filgoal statement of the ground was compared with the FotMob one
        # and nothing else was. The ysscores page states a ground too, and a row that shows one while another
        # source names a different stadium must not read as agreement. The
        # centre row is deliberately NOT a candidate - its short ground name against a page's full name made 213
        # 'conflicts' of which nearly all were the same ground written shorter, and a field that shouts about
        # spelling stops being read when it shouts about the ground.
        if doc.get('venue') and doc['venue'].get('name_ar'):
            note_conflict(doc, 'venue.name_ar',
                          {'value': doc['venue']['name_ar'],
                           **((doc['venue'].get('provenance') or {}).get('name_ar') or {})},
                          [{'value': (pr or {}).get('venue_ar'), 'source': S_YS,
                            'source_url': (pr or {}).get('source_url'),
                            'read_at_utc': (pr or {}).get('read_at_utc')}])

        # ---- referee
        ref = build_referee(rec, lu, vr, fg, yp, ymid, ys_read_here, layer=ys_layer.get(mk),
                            ef=efa_assignments.get(mk))
        if not ref and rec.get('referee_ar_absent') in ('not_published', 'removed_generated') \
                and (prev_row or {}).get('referee'):
            # same as the venue: the name was withdrawn and nothing states a referee this cycle
            doc.setdefault('absent', {})['referee'] = 'not_published'
        if ref:
            doc['referee'] = ref
            _fm = referee_facts(lu, vr) or {}
            fm_ref = _fm.get('name_ar')
            fg_ref = (fg.get('aux') or {}).get('referee')
            fm_ref_src = _fm.get('name_ar_source')
            if fm_ref and fg_ref and not same_name(fm_ref, fg_ref) and fm_ref_src == 'generated':
                doc['renderings'].append({'field': 'referee.name_ar', 'values': [
                    {'value': fm_ref, 'name_ar_source': 'generated', 'source': S_FOTMOB_MATCH,
                     'source_url': lu.get('source_url') or vr.get('source_url'),
                     'read_at_utc': lu.get('read_at_utc') or vr.get('read_at_utc')},
                    {'value': fg_ref, 'name_ar_source': 'source', 'source': S_FILGOAL,
                     'source_url': fg.get('source_url'), 'read_at_utc': fg.get('read_at_utc')}]})
            elif fm_ref and fg_ref and not same_name(fm_ref, fg_ref):
                doc['conflicts'].append({'field': 'referee.name_ar', 'values': [
                    {'value': fm_ref, 'name_ar_source': fm_ref_src, 'source': S_FOTMOB_MATCH,
                     'source_url': _fm.get('source_url'), 'read_at_utc': _fm.get('read_at_utc')},
                    {'value': fg_ref, 'name_ar_source': 'source', 'source': S_FILGOAL,
                     'source_url': fg.get('source_url'), 'read_at_utc': fg.get('read_at_utc')}]})

        # The same for the referee - the ysscores page states one and was never
        # compared with the name the row publishes. The centre row is out for the same reason as the ground.
        if doc.get('referee') and doc['referee'].get('name_ar'):
            note_conflict(doc, 'referee.name_ar',
                          {'value': doc['referee']['name_ar'],
                           **((doc['referee'].get('provenance') or {}).get('name_ar') or {})},
                          [{'value': yp.get('referee'), 'source': S_YS,
                            'source_url': 'https://www.ysscores.com/ar/match/%s/x' % ymid,
                            'read_at_utc': ys_read_here}])

        # ---- coaches: filgoal names them for this match; the team page names the team's
        fg_coaches = {c['side']: c['name_ar'] for c in (fg.get('coaches') or [])}
        for side, tid in (('home', rec.get('home_fotmob_id')), ('away', rec.get('away_fotmob_id'))):
            tb = team_blocks.get(str(tid)) if tid else None
            tb_coach = (tb or {}).get('coach')
            c = build_coach(fg_coaches.get(side), fg, tb_coach, tb or {},
                            coach_photos.get(str(tid)) if tid else None)
            if c:
                doc.setdefault('coaches', {})[side] = c
                if c.get('name_ar') and c.get('name_latin') and c.get('name_ar_alternate'):
                    alt = c['name_ar_alternate']['value']
                    if alt and not same_name(c['name_ar'], alt) and c['name_ar_alternate'].get('name_ar_source') == 'generated':
                        doc['renderings'].append({'field': 'coaches.%s.name_ar' % side, 'values': [
                            {'value': c['name_ar'], 'name_ar_source': 'source', 'source': S_FILGOAL,
                             'source_url': fg.get('source_url'), 'read_at_utc': fg.get('read_at_utc')},
                            {'value': alt, 'name_ar_source': 'generated', 'source': S_FOTMOB_TEAM,
                             'source_url': (tb or {}).get('source_url'), 'read_at_utc': (tb or {}).get('read_at_utc')}]})
                    elif alt and not same_name(c['name_ar'], alt):
                        doc['conflicts'].append({'field': 'coaches.%s.name_ar' % side, 'values': [
                            {'value': c['name_ar'], 'name_ar_source': 'source', 'source': S_FILGOAL,
                             'source_url': fg.get('source_url'), 'read_at_utc': fg.get('read_at_utc')},
                            {'value': alt, 'name_ar_source': c['name_ar_alternate'].get('name_ar_source'),
                             'source': S_FOTMOB_TEAM, 'source_url': (tb or {}).get('source_url'),
                             'read_at_utc': (tb or {}).get('read_at_utc')}]})

        # ---- form, h2h, stats, goals
        # form is computed from the centre's own finished matches: the team block it used to be read from is a
        # FotMob page and that source is excluded. See `form_from_centre`.
        for side in ('home', 'away'):
            set_form_side_from_centre(doc, rec, side, form_index, computed_at=_form_computed_at,
                                      archive=form_archive, archive_meta=form_archive_meta, ysmap=ys_365_teams)
        # the published h2h file first (it is re-read on its own schedule); otherwise the meetings the
        # fixture's own FotMob read already carried, so a fixture outside that file is not a blank tab
        hb = h2h_block(pick(h2h, rec)) or page_h2h_block(lu)
        if not hb:
            # the page block the lineup lane publishes for every fixture it read, not only the ones with an XI
            hb = page_h2h_block({'h2h': pick(page_h2h, rec)})

        if hb:
            doc['h2h'] = hb
        # the app's own key first (2026-12-07): match_stats carries the key StatsBook computes from this centre
        # row, so that is the lookup that works. The older ones stay in order for a row the centre cannot key,
        # which keeps its own key, and for a client holding the centre's key through key_map.
        # Statistics are read from this fixture's own row only. The old expression
        # took stats_key_map.get(mk) and read whatever key it pointed at, so 2026-11-29 Ahly x Deportivo took the
        # 2027-01-15 return leg's row while that leg - never played - kept has.stats true. stats_for() proves the
        # key belongs to this fixture and refuses a fixture that has not been played.
        sb, sb_key = stats_for(rec, stats, stats_key_map, mk)
        if sb:
            doc['stats'] = sb
            if sb_key != mk:
                doc['stats_filed_under'] = sb_key
            # A stats block read from another match's page must not say verified.
            # ysscores and fotmob share a match id space, so when the fixture's fotmob id is wrong both reads
            # land on the same wrong page and "two sources agree" proves nothing. data/stats_id_flags.json is the
            # evidence file; it is applied on every build so the flag cannot be lost by the next cycle.
            _mp = fotmob_map.get(mk) or {}
            # the map writes a proven id as status "verified" (363 entries) or "found" (10); both carry the page's
            # own teams and kickoff, which is the rule's test. The 17 "dead" ids are a separate list, never here.
            _map_id = str(_mp.get('fotmob_id') or '') if _mp.get('status') in ('verified', 'found') else ''
            _cited = []
            for _r in (doc['stats'].get('rows') or []):
                for _x in (_r.get('sources') or []):
                    _u = str(_x.get('url') or '')
                    if 'fotmob.com/match/' in _u:
                        _cited.append(_u.rsplit('/match/', 1)[-1].split('/')[0].split('?')[0])
            _cited = sorted(set(_cited))
            _audit = (cited_audit.get(mk) or {})
            _bad_audit = any((e.get('status') or '') == 'unconfirmed_name' for e in (_audit.get('ids') or []))
            # A block whose numbers were read from another match's page is
            # withheld, not relabelled. rebuild_citations can rewrite the url to the proven id, but the numbers in
            # the rows were read off the page the citation named, so rewriting the label leaves a true-looking
            # citation sitting over another match's numbers - which is the defect, not the fix. The block goes, the
            # row says why, and the record carries both identities: the page the numbers came from (its two teams
            # and its kickoff) and the page this fixture's id proves, so nobody has to take the claim on trust.
            _contra = [c for c in _cited if _map_id and c != _map_id]
            if _contra:
                _cited_pages = []
                for _c in _contra:
                    _e = next((x for x in (_audit.get('ids') or []) if str(x.get('fotmob_id')) == _c), None)
                    _cited_pages.append({
                        'fotmob_id': _c,
                        'page_url': (_e or {}).get('page_url') or ('https://www.fotmob.com/match/%s' % _c),
                        'page_home': (_e or {}).get('page_home'),
                        'page_away': (_e or {}).get('page_away'),
                        'page_kickoff_utc': (_e or {}).get('page_kickoff_utc'),
                        'classified': (_e or {}).get('status') or 'no page read for this id'})
                doc['stats_withheld'] = {
                    'cited_ids': _contra,
                    'cited_pages': _cited_pages,
                    'proven_id': _map_id,
                    'proven_page': {'page_url': _mp.get('page_url'), 'page_home': _mp.get('page_home'),
                                    'page_away': _mp.get('page_away'),
                                    'page_kickoff_utc': _mp.get('page_kickoff_utc')},
                    'rows_withheld': len(doc['stats'].get('rows') or []),
                    'rule': 'a stats block whose citation names another match is withheld, never relabelled: the '
                            'numbers in it were read off that page'}
                doc.pop('stats', None)
                doc.setdefault('absent', {})['stats'] = 'cited_page_is_another_match'
            if _map_id and _cited and all(c == _map_id for c in _cited) and not _bad_audit:
                doc['stats']['verified_by_map'] = {'fotmob_id': _map_id, 'page_url': _mp.get('page_url'),
                                                   'page_home': _mp.get('page_home'),
                                                   'page_away': _mp.get('page_away'),
                                                   'checked_at_utc': (load('data/fotmob_match_ids.json') or {}).get('generated_at')}
            else:
                _why = []
                if not _map_id:
                    _why.append('the id map has no proven id for this fixture')
                if _cited and _map_id and any(c != _map_id for c in _cited):
                    _why.append('the cited id %s is not the proven id %s' % (','.join(_cited), _map_id))
                if not _cited:
                    _why.append('the block cites no fotmob id at all')
                if _bad_audit:
                    _why.append('the cited id page carries no matching Latin team name')
                if mk in fotmob_placeholder:
                    _why.append('the id map read a page carrying both of this fixture\'s teams but a round-wide '
                                'placeholder date, so the kickoff time is unconfirmed')
                    doc['stats']['unverified_state'] = 'placeholder_date'
                _n = 0
                for _r in doc['stats'].get('rows') or []:
                    if _r.get('state') == 'verified':
                        _r['state'] = 'id_unverified'
                        _n += 1
                doc['stats']['unverified_reason'] = '; '.join(_why)
                doc['stats']['rows_unverified'] = _n
            fl = stats_id_flags.get(mk)
            if fl and doc.get('stats'):
                for _r in doc['stats'].get('rows') or []:
                    if _r.get('state') == 'verified':
                        _r['state'] = 'id_mismatch'
                doc['stats']['flagged'] = {'reason': fl.get('why'), 'cited_id': fl.get('cited_id'),
                                           'page_title': fl.get('page_title'), 'evidence': fl.get('source'),
                                           'checked_at_utc': (stats_id_flags_doc or {}).get('checked_at_utc'),
                                           'effect': 'rows that said verified now say id_mismatch'}
                doc['stats_flagged_fields_dropped'] = wrong_page_fields(doc, fl.get('cited_id'))
            if doc.get('stats'):
                doc['stats'], _cit = rebuild_citations(doc['stats'], _map_id)
                doc['stats'], _ysc = apply_ys_citation_reads(doc['stats'], ys_reads)

        # 0c12b306 deleted this line with the block above it and left the
        # consumer behind, so `gb` was unbound and every run of this builder - the 3-hourly workflow included -
        # died on the first centre row with UnboundLocalError. Restored.
        # The live lane states the goals on the row it also states the score on, and until now no reader of this
        # builder looked at them: the details screen for a live fixture drew a score with no scorers under it while
        # match_live.json held both goals with names, minutes, assists and photos. A list and the score it is checked
        # against must come from the same read, or a fresh list is dropped for disagreeing with a stale score.
        _live_row = live.get(rec.get('match_key')) or {}
        _live_goals = _live_row.get('goals') if isinstance(_live_row.get('goals'), list) and _live_row.get('goals') \
            else None
        gb = _live_goals or goals_block((pick(events, rec) or {}).get('events'), rec.get('scorers'),
                                        rec.get('match_key'))
        if _live_goals:
            doc['goals_basis'] = {'source': 'match_live.json', 'read_at_utc': _live_row.get('read_at_utc'),
                                  'note': 'the goal list and the score it is checked against are the same read of '
                                          'the live lane'}
        gb, merged_rows = goals_merge(gb)
        kept, goals_absent_reason = goals_reconcile(
            gb, (_live_row.get('score') if _live_goals else None) or rec.get('score'))
        if not kept:
            # Owner 2026-12-18 (parent 02:15): a row with a score and a list that do not agree, with no marker, is a
            # counter that fails. The other half of the same rule is that a cycle which read no goal event at all is
            # not evidence that the goals did not happen. Measured on refresh-match-details run 50194326062: the row
            # 2026-12-17|20:00 published 3 goals, this build produced 0 because live_ticks.json had fallen 217 -> 39
            # rows, and the content guard refused the push - 3 removals with no declaration. The list the published
            # document carries is kept, marked with where it came from, and the fixture is read again next cycle.
            _prev_goals = carry_the_goals_the_published_document_holds(doc, published_doc(rec.get('match_key')))
            if _prev_goals:
                kept = _prev_goals
                goals_absent_reason = None
        goals_corrected = bool(goals_absent_reason)
        if kept:
            doc['goals'] = kept
            if merged_rows:
                doc['goals_merged'] = {'rows': merged_rows,
                                       'rule': 'one goal reported by two feeds is one goal; a cluster counts as '
                                               'the most any single feed reported in it'}

        # ---- teams and players: the info half of the screen (this lane)
        for side, tid in (('home', rec.get('home_team_id')), ('away', rec.get('away_team_id'))):
            tb = team_page_for(tid, club_profile, team_blocks)
            info = team_info_block(side, tid, club_profile, tb, team_crests)
            if info:
                doc.setdefault('teams', {})[side] = info
                name_the_missing_team_name(doc, side, tid, tb)
            pb = players_block(side, tb, player_names_ar)
            if pb:
                doc.setdefault('players', {})[side] = pb

        # ---- what our own two published files already state for this fixture, carried into this document so a
        # screen that opens one match reads one file: the XI, the full table, the club rating, its top scorer and
        # assist leader, and the Arabic opponent name on each of the last five.
        # 2026-12-13 (parent): no reader in this pipeline reads attendance from any source. A screen that shows
        # nothing says the number is missing, not that nobody looked; the field says which it is, so the question
        # is not asked again. setdefault, so a source that one day states attendance is not overwritten here.
        doc.setdefault('attendance', {'state': 'no_source',
                                      'note': 'no source read by this pipeline states attendance'})
        _absent = doc.setdefault('absent', {})
        _lineups = lineups_carried(
            lineups_by_key.get(lineup_identity(rec.get('match_key'), rec.get('home_team_id'),
                                               rec.get('away_team_id'))), _absent)
        if _lineups:
            # One page cannot give two teams. Both sides of a lineup carried from the same source_url means the
            # reader split a single match page in half, so the XI on one side is the other side's - measured
            # 2026-12-12 on مالقا × برشلونة, where the away XI carried جابريل جيسوس and كريم أديمي off a page
            # that was not this fixture. The lineup is not published as a lineup; it says why instead.
            _lh = ((_lineups.get('home') or {}).get('source_url') or '').strip()
            _la = ((_lineups.get('away') or {}).get('source_url') or '').strip()
            if _lh and _lh == _la:
                _absent['lineups'] = (
                    'single_page: both sides name the same source page (%s), so the two XIs are one page split '
                    'in half and neither side can be trusted to be the team it is filed under' % _lh)
            else:
                doc['lineups'] = _lineups
        _srow = pick(stats, rec) or {}
        _carried = stats_carried(rec, _srow, _absent)
        for _side, _block in _carried.items():
            _team = (doc.get('teams') or {}).get(_side)
            if not isinstance(_team, dict):
                for _k in _block:
                    _absent[_k + '_' + _side] = 'no_team_block: this side has no club profile or team page'
                continue
            _prov = _team.setdefault('provenance', {})
            for _k, _v in _block.items():
                _team[_k] = _v
                _prov[_k] = pv(_v.get('source'), None, _v.get('read_at_utc'), computed=False,
                               stated_by=_v.get('stated_by'))
        form_opponent_ar(doc, rec, _srow)

        # the commentator the centre states travels with the document, with the state that says which kind of
        # answer it is; a row with neither a name nor a state publishes no block
        _commentators = commentators_block(rec)
        if _commentators:
            doc['commentators'] = _commentators
        # the broadcaster travels with the document beside the commentator, from the same centre row: a row that
        # states no channel publishes no block rather than an empty one
        _channel = channel_block(rec, (center or {}).get('updated_at'))
        if _channel:
            doc['channel'] = _channel
        # every channel and every satellite line, beside the single channel the older screens read
        _bc, _bc_why = broadcasts_block(sat_broadcasts.get(rec.get('match_key')), _sat_stamp)
        if _bc:
            doc['broadcasts'] = _bc
        elif _bc_why:
            _absent.setdefault('broadcasts', _bc_why)
        # where the two sides sit in the competition's table, or the reason the document cannot say: a block with
        # one row found and one guessed is not published at all
        _standings, _standings_why = standings_sides(rec, _standings_doc, standings_ties, standings_names)
        if _standings:
            doc['standings'] = _standings
        elif _standings_why:
            doc.setdefault('absent', {})['standings'] = _standings_why
        # the club's league totals, computed from our own standings file rather than carried out of match_stats:
        # the copy that file held was a FotMob team-page read on 2026-12-04 whose source the owner excludes, and
        # a number from an excluded source is worse than no number. The block carries `as_of` and `current_table`
        # because a league table is the table as it stands, not the table as it stood on the day of the match.
        _tf, _tf_why = table_full_from_standings(_standings, _standings_why)
        if _tf:
            for _side, _b in _tf.items():
                _team = (doc.get('teams') or {}).get(_side)
                if not isinstance(_team, dict):
                    _absent['table_full_' + _side] = 'no_team_block: this side has no club profile or team page'
                    _absent.setdefault('table_full', 'no_team_block')
                    continue
                _team['table_full'] = _b
                _team.setdefault('provenance', {})['table_full'] = pv('competition_standings', None, None,
                                                                     computed=True)
        else:
            _absent['table_full'] = _tf_why
            for _side in ('home', 'away'):
                _absent['table_full_' + _side] = _tf_why
        # the club rating's only source is a FotMob team page the owner excludes, so the row names that and no
        # value is published: the same treatment the form block already gets, in the same words.
        _absent['team_rating'] = TEAM_RATING_ABSENT
        # the scorer and assist blocks come from our own competition lists, with the club's players marked inside
        # them: a player's rank in the league, never presented as the club's own top scorer
        _sc, _sc_why = scorers_from_competition(rec, scorers_doc)
        for _key, _sides in _sc.items():
            for _side, _b in _sides.items():
                _team = (doc.get('teams') or {}).get(_side)
                if not isinstance(_team, dict):
                    _absent[_key + '_' + _side] = 'no_team_block: this side has no club profile or team page'
                    continue
                _team[_key] = _b
                _team.setdefault('provenance', {})[_key] = pv('competition_scorers', None, None, computed=True)
        for _key, _why in _sc_why.items():
            _absent[_key] = _why
        # 2026-12-13 (parent 23:08): the block the details screen draws its team numbers from, built from what this
        # document already computes. Nothing is carried out of match_stats.json's teamInfo: that block's only writer
        # read an excluded source and it survived on one row of 424.
        _ti = team_numbers_block(doc, _absent)
        if _ti:
            doc['teamInfo'] = _ti
        # the scorers table's rows for these two sides, or the reason the document cannot say: the league's list
        # is published with the two sides named inside it, never as if its twenty men played this match
        _scorers, _scorers_why = scorers_sides(rec, scorers_doc)
        if _scorers:
            doc['scorers'] = _scorers
        elif _scorers_why:
            doc.setdefault('absent', {})['scorers'] = _scorers_why
        # what happened in the match, from the events lane's own row for this fixture: no row, no block, and the
        # document says which of the two it is
        _events, _events_why = events_block(rec, events_doc)
        if _events:
            doc['events'] = _events
        elif _events_why:
            doc.setdefault('absent', {})['events'] = _events_why
        # ---- absence, with the reason the source that owns the field can give
        # One `probed` flag for the whole fixture let a row say a page had been read
        # when the page that states the field had never been fetched. Each field now answers for its own source.
        # the id the form side was actually looked up under: the FotMob id the centre proves, else the team id
        _hid = str(rec.get('home_fotmob_id') or rec.get('home_team_id') or '')
        _aid = str(rec.get('away_fotmob_id') or rec.get('away_team_id') or '')
        _team_page = bool(team_blocks.get(_hid) or team_blocks.get(_aid))
        field_reads = {
            'venue': bool(lu or vr or fg or pr or attempt),
            'referee': bool(lu or vr or fg or yp or attempt),
            'round': bool(vr or fg or yp or pr or rec.get('round_ar') or attempt),
            'coaches': bool(fg or _team_page),
            'form': _team_page,
            'h2h': bool(h2h.get(mk) or page_h2h.get(mk) or lu),
            'stats': bool(stats.get(mk) or live.get(mk)),
            'goals': bool(events.get(mk) or live.get(mk) or rec.get('scorers')),
        }
        # A field with one side in it counted as present, so the blank side carried no reason at all. The record
        # answers per side now, and a missing side says which state left it blank.
        _tid_h, _tid_a = str(rec.get('home_team_id') or ''), str(rec.get('away_team_id') or '')
        _cp_h, _cp_a = bool(club_profile.get(_tid_h)), bool(club_profile.get(_tid_a))
        _tp_h = team_page_for(_tid_h, club_profile, team_blocks)
        _tp_a = team_page_for(_tid_a, club_profile, team_blocks)
        field_reads['teams'] = bool(_cp_h or _cp_a)
        field_reads['players'] = bool(_tp_h or _tp_a)
        # `HAS_FIELDS` gained these two and `field_reads` did not, so the loop below asked for a key that was not
        # there and raised KeyError: 'table_full' on the first row: the details lane died at 03:29Z and stayed
        # dead, every run red, because the loop is inside the row builder and no row ever finished. `table_full`
        # is computed from our standings file, so a truthy value there means the field was read; `team_rating`
        # has no source but the excluded one, so it is never read and its absence reason is set above.
        field_reads['table_full'] = bool(_tf)
        field_reads['team_rating'] = False
        field_can = {'coaches': bool(fg or _team_page), 'form': _team_page,
                     'teams': bool(_cp_h or _cp_a), 'players': bool(_tp_h or _tp_a)}
        _form_have = doc.get('form') or {}
        # form is computed, not read, so the sides "read" and the sides "with" are the same sides by
        # construction; the number that moves is `coverage_counts.form.present`.
        _form_read = [s for s in ('home', 'away') if (doc.get('form') or {}).get(s)]
        for fname in HAS_FIELDS:
            pub.setdefault(fname, {'pages_read': 0, 'pages_with': 0})
            if fname == 'form':
                # the field counter counts a fixture once when either side is present, which is how a form on one
                # side read as covered; the sides are counted apart so the blank half is a number and not a gap
                pub[fname].setdefault('sides_read', 0)
                pub[fname].setdefault('sides_with', 0)
                pub[fname]['sides_read'] += len(_form_read)
                pub[fname]['sides_with'] += sum(1 for s in ('home', 'away') if _form_have.get(s))
            if field_reads[fname]:
                pub[fname]['pages_read'] += 1
            # `table_full` lives under each side of `teams` and `team_rating` never holds a value, so
            # `doc.get(fname)` read None for both and the tree counted them missing on every row.
            if field_present(fname, doc):
                pub[fname]['pages_with'] += 1
            else:
                # form answers per side, and these two already carry the reason their own code wrote above;
                # a generic `absent_reason` here would replace a specific one with a vaguer one.
                if fname not in ('form', 'table_full', 'team_rating'):
                    doc['absent'][fname] = absent_reason(field_reads[fname], field_can.get(fname), probed,
                                                         _unread_why)
        # `form` answers for each side, not for the block: a block present with one side missing is still a
        # gap, and the row has to say which side it is short of.
        _form_why = form_absence_from_centre(doc, rec, form_index, form_seen)
        if _form_why:
            doc['absent']['form'] = _form_why
        else:
            doc['absent'].pop('form', None)
        if goals_absent_reason:
            doc['absent']['goals'] = goals_absent_reason
        if not doc.get('h2h'):
            # the block is published only when it carries a meeting, so its absence is a code, not a sentence
            # (owner 2026-12-10). The published file's own row knows why; a fixture it does not cover falls back to
            # what this cycle read.
            doc['absent']['h2h'] = (h2h_absence(pick(h2h, rec),
                                               source_read=bool(_h2h_split_index().get(rec.get('match_key'))))
                                    or h2h_absent_reason(field_reads['h2h'], bool(page_h2h_doc), False, probed,
                                                         has_source_id=bool(pick(fotmob_map, rec))))
        # ---- coverage: which sources were read for venue and referee, and what each of them did not carry
        _att_page = (attempt or {}).get('page') or {}
        _fm_v = lu.get('venue') or vr or None
        _cov_sources = {
            'venue': [x for x in (
                source_read(S_FOTMOB_MATCH, lu_key or vr_key,
                            lu.get('source_url') or (vr or {}).get('source_url') or _att_page.get('source_url'),
                            lu.get('read_at_utc') or (vr or {}).get('read_at_utc') or _att_page.get('read_at_utc'),
                            (_fm_v or {}).get('name') or (_fm_v or {}).get('stadium') or _att_page.get('stadium')),
                source_read(S_FILGOAL, fg_key, fg.get('source_url'), fg.get('read_at_utc'), fg.get('venue_ar')),
                source_read(S_YS, pr_key, pr.get('source_url'), pr.get('read_at_utc'), pr.get('venue_ar')),
            ) if x['read_at_utc'] or x['url']],
            'referee': [x for x in (
                source_read(S_FOTMOB_MATCH, lu_key or vr_key,
                            lu.get('source_url') or (vr or {}).get('source_url') or _att_page.get('source_url'),
                            lu.get('read_at_utc') or (vr or {}).get('read_at_utc') or _att_page.get('read_at_utc'),
                            lu.get('referee') or (vr or {}).get('referee') or (vr or {}).get('referee_ar')
                            or _att_page.get('referee')),
                source_read(S_FILGOAL, fg_key, fg.get('source_url'), fg.get('read_at_utc'),
                            fg.get('referee_ar') or fg.get('referee')),
                source_read(S_YS, pr_key, pr.get('source_url'), pr.get('read_at_utc'), pr.get('referee_ar')),
            ) if x['read_at_utc'] or x['url']],
        }
        _cov_not_read = {
            'venue': [n for n, ok in ((S_FOTMOB_MATCH, bool(lu or vr or _att_page)), (S_FILGOAL, bool(fg)),
                                      (S_YS, bool(pr))) if not ok],
            'referee': [n for n, ok in ((S_FOTMOB_MATCH, bool(lu or vr or _att_page)), (S_FILGOAL, bool(fg)),
                                        (S_YS, bool(pr or yp))) if not ok],
        }
        city = (doc.get('venue') or {}).get('city')
        pub.setdefault('venue.city', {'pages_read': 0, 'pages_with': 0})
        if probed:
            pub['venue.city']['pages_read'] += 1
        if city:
            pub['venue.city']['pages_with'] += 1
        if not city:
            doc['absent']['venue.city'] = doc['absent'].get('venue', 'probed_empty' if probed else 'not_probed')
        if not doc['conflicts']:
            doc.pop('conflicts')
        if not doc['renderings']:
            doc.pop('renderings')
        conflicts_total += len(doc.get('conflicts') or [])
        record_conflict_beside_the_value(doc)

        stamp_source_keys(doc, {S_FILGOAL: fg_key, S_YS: pr_key, S_FOTMOB_MATCH: lu_key,
                                'data/match_venue_ref.json': vr_key})
        for hit in foreign_fields(doc, rec):
            doc.pop(hit['source'], None)
            foreign.append(hit)
        if foreign:
            doc['key_mismatch'] = foreign

        # The fixtures FotMob does not carry. 153 of the 495 in the centre have no
        # fotmob id at all, and this builder used to have no source for them, so their venue, referee and round
        # could only ever be absent. 365 is that source when the resolver proved a game id for the fixture; a
        # fixture with neither id says no_source, which is a different fact from probed_empty.
        has_fotmob = bool(pick(stats, rec).get('fotmob_match_id'))
        # The resolver's file is not the only place a proved 365 game id lives: a row that already published a
        # venue, a referee or a round states the id it was read from in that value's provenance, and a fixture the
        # resolver has since dropped from its file would otherwise stop publishing the ground it already has.
        # `fill_from_365` still refuses a game whose competitors are not this fixture, so a stale id cannot put
        # another match's stadium here.
        _prev_doc_365 = published_doc(mk)
        fid, _fid_from = id_for_read(rec, g365, _prev_doc_365)
        if fid and needs_365(doc, _prev_doc_365):
            if _fid_from == 'provenance':
                provenance_id_reads += 1
            _g365 = game_365(fid)
            if _g365.get('error'):
                # The second page read in this file dropped its refusal the same way
                # the match page did - fill_from_365 returns on an error object, so a 429 from 365 looked exactly
                # like a game that carries nothing. Same shape as the match-page line, and the same reason it is
                # here: the fixture key only exists at the caller. The state it publishes carries the same
                # `read_failed` token as the match-page branch, so a client branches once, not twice.
                _e365 = str(_g365['error'])[:160]
                print('365 GAME UNREADABLE %s game %s: %s' % (mk, fid, _e365))
                for _f in ('venue', 'referee', 'round'):
                    _prev365 = str((doc.get('absent') or {}).get(_f) or '')
                    if not doc.get(_f) and not _prev365.startswith('read_failed'):
                        doc.setdefault('absent', {})[_f] = (
                            'read_failed (365, %s): the 365 game for this fixture could not be read this '
                            'cycle, so no source states it' % _e365)
                # The player numbers ride in the same read, so a read that failed is also why there are none: the
                # row states the same failure rather than leaving the block absent with nothing said about it.
                if not doc.get('player_stats'):
                    doc.setdefault('absent', {})['player_stats'] = (
                        'read_failed (365, %s): the 365 game for this fixture could not be read this cycle, so '
                        'no per-player numbers were read' % _e365)
            fill_from_365(doc, _g365, fid, restate=(_fid_from == 'provenance'))
            # The player numbers travel in the same read as the venue and the referee: the game is already here,
            # so this is a second look at one response rather than a new request. A game with no player numbers
            # (a fixture that has not kicked off) publishes no block, and says so in `absent` rather than shipping
            # an empty one.
            _ps, _ps_why = player_stats_verdict(_g365, fid, doc.get('home_ar'), doc.get('away_ar'),
                                                doc.get('kickoff_utc'))
            if _ps:
                doc['player_stats'] = _ps
            elif _ps_why:
                doc.setdefault('absent', {})['player_stats'] = _ps_why
            # The venue and the referee are the two fields the gate counts as missing, and 365 is a source for
            # both: a row whose coverage says "read this cycle" must name this read, or the row publishes a
            # value and a statement that no source states it in the same document.
            if isinstance(_g365.get('game'), dict) and not _g365.get('error'):
                _g_365 = _g365['game']
                _read_365 = _g365.get('_read_at_utc')
                _url_365 = GAME_365_URL % fid
                _cov_sources.setdefault('venue', []).append(
                    source_read(S_365, fid, _url_365, _read_365, (_g_365.get('venue') or {}).get('name')))
                _cov_sources.setdefault('referee', []).append(
                    source_read(S_365, fid, _url_365, _read_365,
                                ((_g_365.get('officials') or [{}])[0] or {}).get('name')))
                for _f in ('venue', 'referee'):
                    _cov_not_read[_f] = [n for n in (_cov_not_read.get(_f) or []) if n != S_365]

        # 2026-12-11 (parent): a finished match that carries no per-player numbers says which fact stops it, and
        # the sentence is recomputed every cycle while the row has no block. The resolver's file moves under it -
        # a day it carried yesterday may be dropped today, and a fixture it dropped may be proved tomorrow - so a
        # derived sentence is this cycle's account, not a fact to keep. A sentence a read wrote is an answer and is
        # left alone.
        if (str(doc.get('status') or '') == 'finished' and not doc.get('player_stats')
                and (not (doc.get('absent') or {}).get('player_stats')
                     or player_stats_reason_is_derived((doc.get('absent') or {}).get('player_stats')))):
            doc.setdefault('absent', {})['player_stats'] = player_stats_absence_reason(
                mk, has_fotmob, g365_days)

        # the attempt path's own match page: filled after the 365 game and the centre, so it adds the fields they
        # do not carry (the coach of each side) instead of replacing an Arabic venue with a Latin one.
        if attempt and attempt.get('page'):
            fill_from_match_page(doc, attempt['page'])

        # 365 answers the fixtures it carries a game for, but the resolver's id can
        # point at another event, and then the endpoint names a different match and fill_from_365 refuses it,
        # leaving a row on the card with nothing behind it while this fixture's own page states the ground. A
        # proven FotMob match id is that page, so a fixture still to come reads it for the ground and the referee.
        if not played(rec) and (not doc.get('venue') or not doc.get('referee')):
            _gmap = fotmob_map.get(mk) or {}
            _gid = str(_gmap.get('fotmob_id') or '') if _gmap.get('status') in ('verified', 'found') else ''
            if _gid.isdigit():
                # When this page is the row's only source for the coach,
                # the coach comes with the ground. `details-proven-id-recut-875e9ff0.patch` is the file that
                # exposed it: the second cycle loses the coach when a ground_only page is the row's only coach
                # source - ground_only leaves it out, the row is stopped for a field this read could have
                # restated, and the coverage guard refuses the write (416 -> 408). A row that already states a
                # coach keeps it; this read only fills the gap.
                fill_from_match_page(doc, match_page(_gid), ground_only=True,
                                     coach_if_missing=not doc.get('coaches'))

        # A coach is time-specific. The team overview page answers "who coaches this
        # team now" - the right answer for a fixture still to come, the wrong one for a match played three weeks
        # ago - so a played fixture is re-derived from that match's own lineup block. The lineup file already on
        # disk holds that read; where there is none, the match page is read. Only fields the row does not state
        # are filled, except the coach on a played fixture, and the name it replaces stays under `superseded`.
        if rec.get('status') == 'finished':
            if lu:
                fill_from_match_page(doc, lineup_page(lu))
            _pg = fotmob_map.get(mk) or {}
            _pg_id = str(_pg.get('fotmob_id') or '') if _pg.get('status') in ('verified', 'found') else ''
            if not _pg_id:
                _pg_id = str((lu or {}).get('fotmob_match_id') or '')
            _pg_needs = ((not doc.get('venue')) or (not doc.get('referee'))
                         or ratings_wanted(doc)
                         or any(not coach_route_is_match_page(
                                ((doc.get('coaches') or {}).get(side) or {}).get('source_kind'))
                                for side in ('home', 'away')))
            if _pg_id.isdigit() and _pg_needs:
                _page = match_page(_pg_id)
                if not _page.get('error'):
                    fill_from_match_page(doc, _page)
                    fill_the_ratings(doc, _page)
                else:
                    # A read that failed used to leave no trace at all - the caller
                    # simply did not fill, so a refusal from the source looked exactly like a page that carried
                    # nothing, and the fields it owned fell back to "no state recorded". The failure is now a
                    # state on the row and a line in the run log, so a 429 is visible instead of invisible.
                    #
                    # Do not delete this line as noise. It is the only way a non-200 from this source will ever be
                    # countable: two complete runs of this workflow were read on 2026-12-08 and carry no status
                    # code of any kind, because until now the code never wrote one.
                    _err = str(_page.get('error') or 'unreadable')[:160]
                    print('MATCH PAGE UNREADABLE %s fotmob %s: %s' % (mk, _pg_id, _err))
                    # The state starts with `read_failed` because every other state in
                    # this map is a one-word token - probed_empty, not_probed, no_source, not_played,
                    # removed_unwitnessed, source_wrong_match - and a client that switches on tokens would handle
                    # six of them and silently mishandle the seventh, which is the only one that means "we did not
                    # get the page". The sentence after the token is still the written reason the gate reads.
                    # `read_failed` is deliberately NOT in UNKNOWN_STATES: a refusal is a stated fact, not an
                    # unknown, and putting it there would turn a 429 back into a silent data gap.
                    # It replaces a token an earlier build left on the row (`probed_empty` from a cycle that did
                    # get the page is not true of this one), and it does not replace another `read_failed`, so the
                    # two refusal branches cannot fight over the same field.
                    for _f in ('venue', 'referee', 'coaches'):
                        _prev_mp = str((doc.get('absent') or {}).get(_f) or '')
                        if not doc.get(_f) and not _prev_mp.startswith('read_failed'):
                            doc.setdefault('absent', {})[_f] = (
                                'source_not_permitted: the page that states this field is a FotMob page and FotMob '
                                'is excluded as a source by the owner\'s rule, so this build does not read it'
                                if _page.get('refused') else
                                'read_failed (%s): the match page for this fixture could not be read this '
                                'cycle, so no source states it' % _err)
        if not played(rec):
            for fname in ('stats', 'goals'):
                if fname in (doc.get('absent') or {}):
                    doc['absent'][fname] = 'not_played'
        if not has_fotmob and not fid:
            for fname in ('venue', 'referee', 'round'):
                if fname in (doc.get('absent') or {}):
                    doc['absent'][fname] = 'no_source'

        # A rebuild may not turn a published field into not_probed. If this build has no
        # value for a field the previous index published, either a source lost it or a probe result was dropped -
        # both are bugs, and both must stop the build instead of quietly relabelling themselves.
        # Statistics and goals cannot exist for a fixture that has not been played, so a
        # row that loses them is being corrected, not degraded. Every other field keeps the old value.
        allow = list(('stats', 'goals')) if not played(rec) else []
        if goals_corrected:
            allow.append('goals')
        # a flagged stats block is a correction, not a loss: the rows changed state on purpose
        if (doc.get('stats') or {}).get('flagged') or (doc.get('stats') or {}).get('unverified_reason'):
            allow.append('stats')
        # a venue or referee dropped because it was read from another match's page is a correction too: the
        # value is known wrong, not lost, so the row publishes instead of stopping and keeping it one more cycle
        for _f in (doc.get('stats_flagged_fields_dropped') or ()):
            if _f not in allow:
                allow.append(_f)
        # Five rows went blank this way and said `probed_empty`, which reads as "a page
        # was read and had nothing" - not what happened. The row now says the value came from another match's page
        # and was removed, at the field's own name and at its nested values.
        _wrong = list(doc.get('stats_flagged_fields_dropped') or ())
        if _wrong:
            _cited = ((doc.get('stats') or {}).get('flagged') or {}).get('cited_id')
            _why = ('read from a page filed under another fixture id (%s), so the value was removed rather than '
                    'shown; a correction, not a loss' % (_cited if _cited else 'id not recorded'))
            # only a field that is actually gone is recorded as removed: a field the wrong page named and a
            # correct source then restated is present, and saying it is missing would contradict the value
            _gone = [f for f in _wrong if not doc.get(f)]
            for _f in _gone:
                doc['absent'][_f] = 'source_wrong_match'
                # The token alone is not an explanation. A reader that knows the
                # vocabulary looks for a sentence at absent_reason[field] or dropped_reason[field], and this row
                # carried its sentence only at dropped.reason - so it read as unexplained while being explained.
                # The sentence is written at both keys now, and the token stays for anything that counts states.
                doc.setdefault('absent_reason', {})[_f] = _why
                for _nested in ('%s.city' % _f, '%s.country_code' % _f, '%s.capacity' % _f):
                    if _nested in (doc.get('absent') or {}):
                        doc['absent'][_nested] = 'source_wrong_match'
                        doc.setdefault('absent_reason', {})[_nested] = _why
            if _gone:
                # The gate reads a written reason from stopped.reasons[field],
                # stopped.reason, absent_reason[field] or dropped_reason[field]. This row's prose was written at
                # dropped.reason only, which the gate does not read, so it reported "source_wrong_match, no
                # written reason" for a row that did write one. It is written where the reader looks.
                doc.setdefault('dropped_reason', {}).update({_f: _why for _f in _gone})
                _d = doc.setdefault('dropped', {'fields': [], 'allowed': [], 'reason': _why})
                _d['fields'] = sorted(set(_d.get('fields') or []) | set(_gone))
                _d['allowed'] = sorted(set(_d.get('allowed') or []) | set(_gone))
                _d['reason'] = _why
                _d['wrong_page'] = {'cited_id': _cited, 'fields': sorted(_gone)}
        allow = tuple(allow)
        reads = [n for n, ok in (('filgoal page', bool(fg)), ('venue/ref page', bool(vr)),
                                 ('lineup file', bool(lu)), ('365 page', bool(yp)),
                                 ('probe page', bool(pr)), ('first read (attempt)', bool(attempt))) if ok]
        # A stopped row republished the whole previous document and then
        # updated only status, score and kickoff from the centre, so a competition label the centre had since
        # corrected stayed on the row for as long as the row stayed stopped - the one entry the owner was told
        # was fixed went on showing "الدوري الإنجليزي | الدرجة الأولى" after match_center.json had dropped the
        # pipe. These are centre facts, not page facts: the stop holds back the field it cannot prove, never a
        # value this build can read from the centre on the same cycle.
        centre_facts = {'status': rec.get('status'), 'score': rec.get('score'),
                        'kickoff_utc': rec.get('kickoff_utc'),
                        'competition_ar': competition_label(rec.get('competition_ar')),
                        'competition_full_ar': competition_label(rec.get('competition_full_ar')),
                        'home_ar': rec.get('home_ar'), 'away_ar': rec.get('away_ar')}
        # Before the stop rule reads the row, not after: the reason the row publishes is derived from the score
        # this build holds, and a guard that runs first compares the previous document against a row that has not
        # written its reason yet and calls the sentence a lost value.
        apply_goals_absence(doc)
        retire_a_block_with_no_permitted_source(doc)
        _carried_labels = carry_h2h_labels(doc, published_doc(mk), dropped=h2h_names_dropped)
        stopped, allowed = note_dropped(doc, prev_row, allow=allow)
        # The same rule at any depth, from the file this build replaces.
        stopped = sorted(set(stopped) | set(note_nested(doc, published_doc(mk), allow=allow, reads=reads)))
        # Every block says which of the three it is, so a counter can count defects
        # instead of adding "no source can state this" to "we failed to fill it". Computed last, because a field
        # can still change its state above (a value read from another fixture's page is removed and says so).
        # a value and a reason it is missing cannot both stand: the reason goes, with the removal recorded
        _npr, _fpr = count_probed_unread(doc, probed)
        if _npr:
            # Counted, named and repaired below. The repair renames the cell to `not_read_this_cycle`, so a count
            # taken before it stopped the whole write on cells the build had already fixed - owner rule
            # 2026-12-12 (parent): one cell must not stop the feed. What still refuses is a contradiction the
            # repair cannot clear, and the number repaired is printed so the path that produced it is still read.
            probed_unread_repaired += _npr
            if len(probed_unread_examples) < 5:
                probed_unread_examples.append('%s %s' % (mk, ','.join(_fpr)))
        not_probed_on_probed += reconcile_probed_reasons(doc, probed)
        _left, _fleft = count_probed_unread(doc, probed)
        if _left:
            probed_unread_built += _left
            probed_unread_rows.add(mk)
            if len(probed_unread_examples) < 5:
                probed_unread_examples.append('%s %s (not repaired)' % (mk, ','.join(_fleft)))
        refuse_unwitnessed_return(doc, prev_row, published_doc(mk))
        a_field_states_the_language_it_is_in(doc)
        stale_absent_dropped(doc, doc.get('absent'))
        drop_build_mark_reasons(doc)
        state_a_reason_where_none_was_written(doc)
        doc['coverage'] = field_coverage(doc, _cov_sources, _cov_not_read)
        # A proven id earns the row a read, but a read that comes back with nothing at
        # all does not put an entry in the index. The index's population is the fixtures something has been read
        # FOR, and an entry whose every field is absent only dilutes the gate's publication measure.
        if not prev_row and not any(doc.get(_f) for _f in ('venue', 'referee', 'round', 'coaches',
                                                          'form', 'h2h', 'stats')):
            unread += 1
            continue
        # 2026-12-12 19:52 (parent): the index row copies `doc['absent']` here, and the pass that writes why a
        # referee is missing runs later - at the document funnel, after the index has already been written. So the
        # reason reached the document and never the index, `coverage_lost` read the index and saw 203 rows that lost
        # a referee without saying anything, and refused the write: the deep dataset has not published since
        # 12:26:50Z. The reason is written before the copy now. The funnel still calls the same pass; it returns 0
        # on a row that already says why.
        say_why_a_referee_block_is_missing(doc)
        # 2026-12-15 10:47 Cairo (parent): after that pass, not before it. Called first, this token took the place of
        # the builder's own word on 29 rows and moved them out of `not_probed` into `missing` - the defect count rose
        # 118 -> 147 on the 08:41Z index for a fact that was already stated. The pass above owns the block reason
        # wherever it speaks; this one fills only the blank it leaves on a row holding a Latin name off a host this
        # build may not publish.
        referee_names_ar.state_the_block(doc)
        index_rows[mk] = {
            'competition_ar': comp, 'home_ar': rec.get('home_ar'), 'away_ar': rec.get('away_ar'),
            'kickoff_utc': rec.get('kickoff_utc'), 'status': rec.get('status'),
            'has': {f: field_present(f, doc) for f in HAS_FIELDS},
            'has_city': bool(city),
            'absent': doc['absent'],
            'conflicts': len(doc.get('conflicts') or []),
            'probed': probed,
        }
        # The row carries its own team ids, so the decided name needs no crosswalk and no name matching: the id
        # finds the decision, and the fold decides whether the row's spelling is that word written another way.
        # `أيوبسبور` becomes `أيوب سبور` because the two fold to one key; `نيوكاسل يونايتد` is left alone because it
        # is a different name, not a different spelling of the table's word (owner 2026-12-11). A row with no id,
        # or an id the table has no decision for, keeps exactly what the feed printed.
        for _side in ('home', 'away'):
            _field = _side + '_ar'
            _want = team_names.decided_name(rec.get(_side + '_team_id'), index_rows[mk].get(_field))
            if _want:
                index_rows[mk][_field + '_renamed_from'] = index_rows[mk][_field]
                index_rows[mk][_field] = _want
        if attempt:
            index_rows[mk]['first_read'] = ', '.join(r['source'] for r in attempt['reads'])
        if doc.get('dropped'):
            index_rows[mk]['dropped'] = doc['dropped']['fields']
        # The gate walks index rows and reads a written reason from dropped_reason[field]
        # or absent_reason[field]. The prose was written into the per-match file only, so a row that lost a field to
        # another fixture's page still read "source_wrong_match, no written reason" to a reader that never opens the
        # file - the row that blocked the baseline pin was exactly that. The reason is mirrored here, where the
        # reader looks, and the per-match file keeps its own copy.
        for _rk in ('dropped_reason', 'absent_reason'):
            if doc.get(_rk):
                index_rows[mk][_rk] = doc[_rk]
        # The index always says how many values on this row came from another
        # fixture's page. A field written only when it has something to say cannot be told apart from a field the
        # builder stopped writing, so 0 has to be a real 0.
        index_rows[mk]['key_mismatch'] = mismatch_keys(doc)
        # The entry names the file this build writes for it, from the same
        # slug() the write loop uses. The lineups listing is not the record of this directory: it spells most
        # fixtures with hashed team ids, so a keyed lookup there reports "no file" for matches that have one.
        fn_rel = os.path.join(OUT_DIR, slug(mk) + '.json')
        index_rows[mk]['file'] = fn_rel
        if stopped:
            # The stopped row publishes the centre's facts. A missing referee country
            # froze a status, a score and a timestamp that were never in doubt; the field goes, the facts stay.
            _base = published_doc(mk) or {}
            _kept = dict(_base) if _base else {k: v for k, v in doc.items() if k not in ('dropped', 'stopped')}
            _kept.update(centre_facts)
            # A stop holds back the field it cannot prove, not the fields this build
            # proved. The published row stood in for the whole record, so a venue this build read from its own
            # match page was thrown away because a different block (stats) could not be restated - and because the
            # published file never gained it, every later build threw it away again. A block this build proved
            # fills a gap the published row has, and never overwrites a value that row already carries.
            _proved_here = {_f: doc[_f] for _f in HAS_FIELDS
                            if doc.get(_f) and not _kept.get(_f)}
            _kept.update(_proved_here)
            # A field this build read again from the page the published row already cites is not a value to
            # publish over one: it is the same value carrying this cycle's read time. Holding it back keeps a
            # read time that is no longer true and makes the row record the field as dropped for want of a
            # source it has just read.
            _restated = {_f: doc[_f] for _f in HAS_FIELDS
                         if doc.get(_f) and _kept.get(_f) and restate_same_source(_kept[_f], doc[_f])}
            _kept.update(_restated)
            if _restated and isinstance(_kept.get('absent_dropped'), dict):
                _kept['absent_dropped'] = {k: v for k, v in _kept['absent_dropped'].items()
                                           if k not in _restated}
                if not _kept['absent_dropped']:
                    _kept.pop('absent_dropped', None)
            # A removal this build did not witness must say so. The stopped row used
            # to inherit the previous index row's absent map, so a venue the last build published and this one
            # cannot restate still read `probed_empty` - a claim that a page was read and carried nothing, which
            # this build cannot make about a value it never saw go. The field now says the removal was not
            # witnessed, and the row carries the drop it is stopped for instead of only naming the stop.
            _absent_eff = dict(prev_row.get('absent') or {})
            _absent_eff.update(doc.get('absent') or {})
            for _f in _restated:
                _absent_eff.pop(_f, None)
            # a field this build has no value for, that a page was said to have read and not carried, is the
            # false claim: nothing here saw it go. It keeps its place in the map and changes what it says.
            _unwitnessed = name_the_unwitnessed_removal(_absent_eff, _kept, doc, published_doc(mk),
                                                        reads=reads)
            # A stop holds back the field it cannot prove, not the fields this build
            # proved. The published row stood in for the whole record, so a venue this build read from its match
            # page was thrown away because a different block (stats) could not be restated - and because the
            # published file never gained it, every later build threw it away again. It is not published here
            # (that is a change to what the screen shows and it gets its own patch), but the row now says so
            # instead of calling it a value nobody witnessed leaving.
            # A block this build read from a published source is a value we have, not an invention, so a stopped
            # row carries it: the stop withholds what it cannot prove, and dropping a block the build just read is
            # loss rather than caution. Each carried block names its own source and read time, nothing here
            # overwrites a value the published row already carries, and the reason that called it missing goes.
            _extra = {k: doc[k] for k in CARRIED_BLOCKS if doc.get(k) and not _kept.get(k)}
            _kept.update(_extra)
            _conf_extra, _conf_keys = stats_conflicts_carried(_kept.get('stats'), doc.get('stats'))
            if _conf_extra:
                _kept['stats']['conflicts'] = _conf_extra
            _team_extra, _team_carried = team_blocks_carried(_kept.get('teams'), doc.get('teams'))
            if _team_extra:
                _kept['teams'] = _team_extra
            for _f in list(_extra) + ['%s_%s' % (k, side) for k, side in _team_carried]:
                _absent_eff.pop(_f, None)
            _held_by_stop = {_f: 'held_by_stop' for _f in HAS_FIELDS
                             if doc.get(_f) and not _kept.get(_f)}
            _absent_eff.update(_held_by_stop)
            _kept['stopped'] = dict(doc.get('stopped') or {},
                                    reasons={f: stop_reason(f, _absent_eff, reads) for f in stopped})
            _kept['absent'] = _absent_eff
            # A stopped row publishes the document the build that stopped it wrote, so a disagreement recorded in
            # `conflicts` alone would stay unread beside the value for as long as the row keeps stopping. The
            # sentence is written on the row that is published, from the entries the row already carries.
            record_conflict_beside_the_value(_kept)
            apply_goals_absence(_kept)
            # the stopped row says which of the three states each block is in, from the map it actually publishes
            _kept['coverage'] = field_coverage(_kept, _cov_sources, _cov_not_read)
            docs[mk] = _kept
            _row = row_file(stopped_row(prev_row, _kept['stopped'], _absent_eff, centre_facts, reads),
                            fn_rel, True)
            # the has map is read off what the row now serves, not off the previous file: the index said venue
            # false while the file carried the ground this build read
            refuse_unwitnessed_return(_kept, prev_row, _base)
            stale_absent_dropped(_kept, _row.get('absent') or _absent_eff)
            drop_build_mark_reasons(_kept)
            drop_build_mark_reasons(_row)
            _row['has'] = {f: block_has_value(f, _kept.get(f)) for f in HAS_FIELDS}
            _row['has_city'] = bool((_kept.get('venue') or {}).get('city'))
            index_rows[mk] = _row

            if _unwitnessed:
                _prior = doc.get('dropped') or {}
                index_rows[mk]['dropped'] = {
                    'fields': sorted(set(_prior.get('fields') or []) | set(_unwitnessed)),
                    'allowed': list(_prior.get('allowed') or []),
                    'reason': _prior.get('reason') or (
                        'no source read this cycle states these and this build has no value for them; it did '
                        'not witness the removal, so the row says that instead of naming a page it never saw '
                        'carry them')}
                if _prior.get('wrong_page'):
                    index_rows[mk]['dropped']['wrong_page'] = _prior['wrong_page']
                index_rows[mk]['absent'] = _absent_eff
            # The stopped row is the last published one, so its foreign keys are the ones that build recorded. A row
            # published before this field existed says null - "not recorded" - rather than a false "none".
            index_rows[mk].setdefault('key_mismatch', None)
            # a known-wrong stats block must not publish as verified even when this row is stopped for
            # another field: the stopped row keeps every previously published value and takes the correction
            # the guard that matters is inside flag_stats_on_published: it returns None when there is no
            # published doc for this key, so a row with no file on disk gets no correction
            if (doc.get('stats') or {}).get('flagged'):
                fixed = flag_stats_on_published(mk, published_doc(mk), stats_id_flags,
                                                (stats_id_flags_doc or {}).get('checked_at_utc'))
                if fixed:
                    fixed.update(centre_facts)
                    keep_stop_on_corrected_doc(fixed, _kept)
                    docs[mk] = fixed
                    index_rows[mk]['stats_flagged'] = {
                        'cited_id': (doc['stats']['flagged'] or {}).get('cited_id'),
                        'page_title': (doc['stats']['flagged'] or {}).get('page_title'),
                        'rows_downgraded': sum(1 for r in (fixed['stats'].get('rows') or [])
                                               if r.get('state') == 'id_mismatch'),
                        'fields_dropped': fixed.get('stats_flagged_fields_dropped') or [],
                        'on_stopped_row': True}
                    for _f in (fixed.get('stats_flagged_fields_dropped') or []):
                        index_rows[mk].setdefault('has', {})[_f] = False
            stopped_rows.append(mk)
            stopped_fields[mk] = list(stopped)
            continue
        docs[mk] = doc

    if stopped_rows:
        # "0 published values changed" and "436 rows stopped" must never look the
        # same from outside, so the line carries its denominator.
        print('stopped %d of %d rows that lost a published field: %s'
              % (len(stopped_rows), len(index_rows),
                 ', '.join('%s (%s)' % (k, ','.join(stopped_fields.get(k) or []) or 'no field named')
                           for k in sorted(stopped_rows)[:5])))
    carried = carry_forward(prev_index, index_rows, _prev_index_doc.get('updated_at'))
    # A reason written for a build mark is not a reason about a fixture, wherever the row came from. A carried row
    # keeps the previous index entry, so scrubbing only the rows this cycle rebuilt left 152 of them on the index
    # long after their documents were clean.
    for _row in index_rows.values():
        if isinstance(_row, dict):
            drop_build_mark_reasons(_row)
    # Before the ghost settlement, not after it: a row the centre keys elsewhere moves to that key, and a key
    # that has moved is no longer a carried row the settlement has to account for.
    ghosts_moved, ghosts_blocked = move_to_centre_keys(index_rows, docs, rows, on_disk=published_doc)
    if ghosts_moved:
        print('rekeyed %d row(s) the centre keys on another kickoff: %s'
              % (len(ghosts_moved), ', '.join(sorted(ghosts_moved)[:5])))
    ghosts_dropped, ghosts_missing = settle_ghosts(rows, index_rows,
                                                   [k for k in carried if k not in ghosts_moved])
    for mk in carried:
        if mk not in stats_id_flags:
            continue
        fixed = flag_stats_on_published(mk, published_doc(mk), stats_id_flags,
                                        (stats_id_flags_doc or {}).get('checked_at_utc'))
        if fixed:
            docs[mk] = fixed
            index_rows[mk]['stats_flagged'] = {
                'cited_id': (stats_id_flags.get(mk) or {}).get('cited_id'),
                'page_title': (stats_id_flags.get(mk) or {}).get('page_title'),
                'fields_dropped': fixed.get('stats_flagged_fields_dropped') or [],
                'carried_forward': True}
            for _f in (fixed.get('stats_flagged_fields_dropped') or []):
                index_rows[mk].setdefault('has', {})[_f] = False
    carried_next_match_dropped = drop_past_next_match_in_carried(carried, docs, published_doc)
    _carried_stripped = strip_generated_in_carried(carried, docs, published_doc)
    # Printed on every cycle, including the one that strips nothing: the line is how a reader tells that this pass
    # is in the build at all. A first cycle after the close names the documents it found and rewrote; every cycle
    # after it prints 0.
    print('generated names: %d carried document(s) still published a rule-built Arabic name'
          % len(_carried_stripped))
    if carried_next_match_dropped:
        print('next_match: %d carried document(s) named a kickoff that has passed; the block is dropped and the team '
              'says why' % len(carried_next_match_dropped))
    if carried:
        print('carried forward %d entries this cycle did not rebuild' % len(carried))

    pub_summary = {}
    for comp, fields in publication.items():
        pub_summary[comp] = {}
        for f, c in fields.items():
            state = 'published' if c['pages_with'] else ('probed_empty' if c['pages_read'] else 'not_probed')
            pub_summary[comp][f] = {'fixtures': c['pages_read'], 'with_field': c['pages_with'], 'state': state}

    # A match_key whose second field is not a time is unusable, because the app splits
    # the key on the pipe. Same rule as the centre and match_stats: hold the row out with its reason, keep it whole,
    # and let it walk back in when a kickoff is announced.
    held_details = {}
    for mk in list(index_rows):
        if not holds_out(mk, index_rows[mk]):
            continue
        held_details[mk] = index_rows.pop(mk)
    if held_details:
        print('held %d match(es) whose key carries no kickoff time: %s' % (len(held_details), ', '.join(held_details)))
    # A fixture the centre carries and this index does not was a silence a consumer
    # could only notice by diffing two files, and even then it could not tell "nothing has been read for this
    # fixture" from "the build dropped it". It is declared here, keyed by its reason.
    _dir = os.path.join(ROOT, OUT_DIR)
    # 2026-12-12 (parent): the fixtures the centre dropped for being outside the 34 competitions leave here, with
    # their files. Before the reachability counts, so what is counted is what is published.
    _dropped_out_of_scope = drop_documents_out_of_scope(docs, index_rows, scope_dropped_keys(), _dir)
    print('dropped_out_of_scope: %d document(s) and index row(s) removed for fixtures the centre dropped out of scope'
          % len(_dropped_out_of_scope))
    not_indexed = not_indexed_block(rows, index_rows, held_details)
    _unnamed = files_the_index_does_not_name(_dir, index_rows)
    for _why, _names in sorted(classify_unnamed_files(_dir, _unnamed, index_rows).items()):
        if _names:
            not_indexed['reasons'][_why] = _names
    # A row that points at a file which is not there is a defect, not an archive: the consumer follows the row and
    # gets nothing. Counted apart from the files, because the two are opposite ends of the same question.
    _row_no_file = sorted(k for k, r in (index_rows or {}).items()
                          if isinstance(r, dict) and r.get('file')
                          and not os.path.exists(os.path.join(ROOT, str(r['file']))))
    if _row_no_file:
        not_indexed['reasons']['row_without_file'] = _row_no_file
    not_indexed['count'] = sum(len(v) for v in not_indexed['reasons'].values())

    # This index is built against a centre that moves every three minutes, so every
    # rebuild states the age of the centre it was built from. Three gate reds tonight were the index lagging a
    # centre that had already been corrected, and nothing in the report said the centre was hours old.
    _centre_stamp = center.get('updated_at')
    _centre_age = None
    if _centre_stamp:
        try:
            _centre_age = int((time.time() - calendar.timegm(
                time.strptime(_centre_stamp, '%Y-%m-%dT%H:%M:%SZ'))) / 60)
        except ValueError:
            _centre_age = None
    # A stats block whose citation was rewritten from another match's page is
    # withheld, and the index row says so - before the counts and the coverage states are computed, so a withheld
    # block is a checked absence with a written reason and never a lost fact. This runs on the finished documents,
    # which is the only place a row rebuilt this cycle and a row carried from an earlier one are judged alike.
    # 2026-12-12 (parent 01:13): the coach read Arabic on the team page and Latin on the match page, because the
    # block that holds his Arabic was never consulted here - measured that night, 1,490 of 2,072 published coach rows
    # had no Arabic and 1,065 of them sat at a club whose block names the same coach in Arabic. This pass runs on the
    # finished documents, before the coverage counts, so a filled row is counted as present and a row that is still
    # Latin keeps its written reason. The spelling is the block's, and the guard is the block's coach name folded
    # against the document's: a club two blocks claim is dropped rather than guessed.
    import coach_names_from_blocks as _coach_names_from_blocks
    # Read the blocks from the directory, not from team_blocks_index.json: the index names fewer blocks than the
    # directory holds, and a block the index has not caught up with still carries a coach's Arabic. Measured on
    # the 2026-12-12T00:22:31Z build: 938 of the 1,066 fillable rows filled, 128 left Latin, all of them at clubs
    # whose block file exists and whose index entry does not.
    _coach_by_club = _coach_names_from_blocks.blocks_by_club(ROOT)
    _coach_filled = _coach_refused = 0
    no_kickoff_renamed = 0
    _centre_keys = {str(r.get('match_key') or '') for r in (center.get('matches') or []) if r.get('match_key')}
    _unverified_final_goals = 0
    for _mk, _detail_row in index_rows.items():
        _doc = docs.get(_mk)
        if _doc is None and (_detail_row.get('has') or {}).get('goals'):
            _doc = published_doc(_mk)
        if isinstance(_doc, dict) and withhold_unverified_final_goals(_doc, _centre_by_key.get(_mk), _detail_row):
            docs[_mk] = _doc
            _unverified_final_goals += 1
    print('finished fixtures whose unwitnessed goal lists were withheld: %d' % _unverified_final_goals)
    for _mk, _doc in docs.items():
        _f, _r = _coach_names_from_blocks.fill(_doc, _coach_by_club, names_guard.fold_latin)
        _coach_filled += _f
        _coach_refused += _r
        withhold_contradicted_block(_doc, _mk, fotmob_map, cited_audit)
        no_kickoff_renamed += name_the_no_kickoff_reason(_doc)
        stamps_dropped_from_docs += strip_build_stamps(_doc)
        stop_names_rejected += len(reject_non_field_names(_doc, published_doc(_mk)))
        # The mark is recorded on every block that names no page - measured 203 of
        # the 331 goals blocks on the 11:34:08Z file - and it is a record of the gap, not a warning to a reader:
        # the screen draws the goals as they are and shows nothing, because a mark on two thirds of the goals is
        # noise and not safety. What it buys is that nobody deletes a goal by comparison while it was never
        # witnessed, which is the failure it exists for.
        if mark_unwitnessed_goals(_doc) and isinstance(index_rows.get(_mk), dict):
            index_rows[_mk]['goals_witness'] = index_goals_witness()
        # `_w` was read here and assigned nowhere, so the build died with
        # NameError on the first document and every cycle since the 13:44 edit was red. The pass writes the
        # record onto the document (`stats_withheld`) and returns a count, so the record is read from the
        # document: a row with no stats block and a withheld record is the row this index entry is about.
        _r = index_rows.get(_mk)
        _w = (_doc.get('stats_withheld') or None) if not _doc.get('stats') else None
        if not _w or not isinstance(_r, dict):
            continue
        _r.setdefault('has', {})['stats'] = False
        _r.setdefault('absent', {})['stats'] = 'cited_page_is_another_match'
        _r['stats_withheld'] = {'cited_ids': _w.get('cited_ids'), 'proven_id': _w.get('proven_id'),
                                'cited_pages': _w.get('cited_pages'),
                                'rows_withheld': _w.get('rows_withheld')}
    coach_photo_only = coach_photo_only_rows(index_rows, docs)
    counts = has_counts(index_rows)
    # the unread rows, by the reason the reader recorded, so the number is read off the file; the rows with no
    # measurement are published beside the reasons instead of inside them
    _ur, _unmeasured = unread_reason_counts(index_rows)
    counts['unread_reasons'] = _ur
    counts['unread_reason_unmeasured'] = _unmeasured
    # The states are read from the row as it will be served, not from the doc that was built for it: a stopped
    # row publishes the previous file, and its absent map is the one the gate will see. Computing the states here
    # is what keeps the two from disagreeing.
    # The rebuild comes first of the three: a row we can rebuild is not a row that needs a reason, and a row
    # we cannot rebuild states why from the path that tried. Printed every cycle with its three counts.
    _tf_filled, _tf_reasoned, _tf_skipped = rebuild_table_full(index_rows, docs, _standings_doc,
                                                              standings_ties, standings_names)
    print('table_full rebuilt: %d row(s) gained the block, %d stated a reason, %d had no club block'
          % (len(_tf_filled), len(_tf_reasoned), _tf_skipped))
    # `has` first, then the reasons: a row whose document carries the table is not a row that needs a reason
    # for not carrying it. Printed every cycle, including the one that changes nothing.
    print('has reconciled with the document: %d row(s)' % len(reconcile_has_with_documents(index_rows, docs)))
    # A row the build did not rebuild still has to say why a block is not published, and this is the last place
    # every served row passes through. Printed every cycle, including the one that fills nothing.
    print('block reasons backfilled: %d row(s) carried without one' % len(backfill_block_reasons(index_rows, docs)))
    for _mk, _r in index_rows.items():
        # One invariant for every row the index serves, rebuilt or carried forward.
        # `absent` says why a field is not shown, so a field the row shows cannot also be explained as missing
        # (the gate counted one value as present and missing at once on four rows), and a field the row shows is
        # not a drop (it counted the same value again in field_dropped). A nested path under a block that is
        # shown stays: venue.country_code can be missing while the venue itself is published.
        _abs = _r.get('absent')
        if isinstance(_abs, dict):
            # The served document decides, not the reason and not `has` on its own.
            # A field the document carries is not a field the row explains as missing: the reason is the stale half
            # (it was written for a read that has since been replaced), so the reason goes and `has` stands, with the
            # removal recorded in `absent_dropped` exactly as `stale_absent_dropped` records it for a document. A
            # field the document does not carry is the other case: `has` was wrong, it goes false and the reason
            # stands. This used to run one way from `has` alone, which published an index saying `missing` about a
            # value the file serves - the screen showed a coach and the index said there was none - and then the
            # coverage guard compared that reading with the previous cycle's and refused the write (416 -> 408).
            # A nested path under a block that is shown stays: venue.country_code can be missing while the venue
            # itself is published.
            _served = docs.get(_mk) if isinstance(docs.get(_mk), dict) else None
            for _f in [k for k in HAS_FIELDS if k in _abs]:
                # `field_present`, not `block_has_value`: `table_full` lives under the two sides of `teams`,
                # and asking the document for a top-level `table_full` read `None` on every row. The loop then
                # said the row did not carry a block the file carries, and it undid the reconcile above.
                _carries = (field_present(_f, _served) if _served is not None
                            else bool((_r.get('has') or {}).get(_f)))
                if not _carries:
                    if (_r.get('has') or {}).get(_f):
                        _r.setdefault('has', {})[_f] = False
                    continue
                _why = _abs.pop(_f)
                _r['absent_dropped'] = dict(_r.get('absent_dropped') or {}, **{_f: _why})
                # A reason that disappears without a trace teaches nobody anything. The old reason stays, and
                # beside it the fact that ended it: the document carries the block. A reader who finds "we said
                # there was no table, and there was" learns where the classifier went wrong.
                _r['absent_dropped_because'] = dict(
                    _r.get('absent_dropped_because') or {},
                    **{_f: 'the served document carries this block; the reason was written for a read that has '
                           'been replaced'})
                if _served is not None and isinstance(_served.get('absent'), dict):
                    _served['absent'].pop(_f, None)
                    _served['absent_dropped'] = dict(_served.get('absent_dropped') or {}, **{_f: _why})
                    _served['absent_dropped_because'] = dict(
                        _served.get('absent_dropped_because') or {},
                        **{_f: 'the served document carries this block; the reason was written for a read that '
                               'has been replaced'})
                _r.setdefault('has', {})[_f] = True
        _d = _r.get('dropped')
        if isinstance(_d, dict):
            _d['fields'] = [f for f in (_d.get('fields') or [])
                            if '.' in str(f) or not (_r.get('has') or {}).get(f)]
            if not _d['fields']:
                _r.pop('dropped', None)
        # Every row the index serves - rebuilt, carried forward from an earlier cycle,
        # or stopped - has to account for every field it stopped publishing, with a state that is not an unknown
        # one and a sentence saying why. A carried row kept the state it was written with and none of the prose, so
        # a correction made two cycles ago read as a loss today. This is the last place every row passes through,
        # so the invariant is enforced here rather than in each of the three paths that build a row.
        reclassify_dropped_fields(_r)
        # The same rule as the document pass, for the rows carried from an earlier
        # cycle and never rebuilt: a row that says a page was read for it may not say `not_probed` on a field. This
        # is the last place every row passes through - rebuilt, carried, stopped - so the invariant lives here too
        # rather than in each of the paths that build a row.
        # A row carried or stopped from an earlier cycle is not this build's writing: it is reclassified and
        # counted here, and the guard above does not refuse for it. The stopped-row path copies the previous
        # row's absent map and never merges this cycle's, which is how the landed chain carries 9 of these
        # (2026-12-15|17:00|ys:189689|ys:8633 and two others, h2h + venue + venue.city each).
        # A stop block carried from an earlier index names whatever that build
        # stopped on. When it names a build stamp the stop was never real: the stamp goes, and a stop left with no
        # field goes with it. Last place every row passes through, so carried and rebuilt rows are treated alike.
        # The stamp filter took `written_at` out of `stopped.fields` and left it
        # in the row's `absent` map on ~172 rows - the same defect one layer down. A build stamp is not a field a
        # page states, so it is not a reason a field is missing either. Removed here, the last place every row
        # passes through, and from the per-match document below, so the two cannot disagree.
        _abs = _r.get('absent')
        if isinstance(_abs, dict):
            for _f in [k for k in _abs if is_a_build_stamp(k)]:
                _abs.pop(_f)
                stamps_dropped_from_absent += 1
        _st = _r.get('stopped')
        if isinstance(_st, dict):
            # `and _st.get('fields')` skipped the block that was ALREADY empty -
            # the guard only cleaned a stop it could see fields on. A block with no field is dropped here whether
            # this build emptied it or an earlier one wrote it empty.
            _named = _st.get('fields') or []
            _kept = [f for f in _named if f not in BUILD_METADATA]
            if len(_kept) != len(_named):
                stamps_dropped_from_stops += len(_named) - len(_kept)
            if _kept:
                _st['fields'] = _kept
                _st['reasons'] = {f: w for f, w in (_st.get('reasons') or {}).items() if f in _kept}
            else:
                _r.pop('stopped', None)
        probed_unread_carried += reconcile_probed_reasons(_r, _r.get('probed'))
        # the same computation the document uses, not a second copy of it (coverage_from_has, 2026-12-08)
        _r['coverage'] = coverage_states(coverage_from_has(_r.get('has'), _r.get('absent')))
    # The guard, in the builder. A row this build built may not say `not_probed`
    # on a field while it says a page was read for it - the two are answers about the same fixture. The build
    # refuses the write and names the cells, so the path that produced them is fixed instead of reclassified.
    # The rule as a guard. A stop that names a build stamp means the stop rule is
    # asking about metadata again, and the write is refused rather than published as a false alarm.
    _meta_stops = [(mk, [f for f in ((r.get('stopped') or {}).get('fields') or []) if f in BUILD_METADATA])
                   for mk, r in index_rows.items()]
    _meta_stops = [(mk, fs) for mk, fs in _meta_stops if fs]
    if _meta_stops or probed_unread_built:
        # Owner rule 2026-12-12 (parent): one contradictory cell must not stop the whole feed. Measured today - a
        # label written on a coach cell that held no name tripped the `not_probed on a probed row` guard, the
        # builder refused the whole write, and the served feed stood still for hours while every other lane
        # published. The rows that would carry the contradiction are held instead: they are not written this cycle,
        # the index does not claim them, the version already published stays up, and the log names every one of
        # them so the path that produced them is still fixed rather than reclassified. A run that holds everything
        # still leaves the index where it was, and the freshness gate on the served file is what says so.
        _held = hold_rows_with_contradictions(docs, index_rows,
                                              {mk for mk, _ in _meta_stops} | probed_unread_rows)
        if _meta_stops:
            print('HELD: %d row(s) stopped on a build stamp, which is not a field: %s'
                  % (len(_meta_stops), '; '.join('%s %s' % (mk, ','.join(fs)) for mk, fs in _meta_stops[:5])))
        if probed_unread_built:
            print('HELD: %d cell(s) on probed rows say not_probed (built this cycle): %s'
                  % (probed_unread_built, '; '.join(probed_unread_examples)))
        print('HELD %d row(s) with a contradictory cell, left as published: %s'
              % (len(_held), ', '.join(_held[:8]) or 'none'))

    # The split the gate needs to keep `venue_missing` worth reading: four answers per field, and a
    # source-grounded absence says which reason it is. The counting lives in one function so a test can hold it.
    # 2026-12-11 (parent 18:15): `has` is the row's claim about the document, and on 94 rows the claim outlived the
    # block - `has.form` was true while the document carried no form and said why (source_not_permitted). A claim
    # derived once and then carried is a claim nobody re-checks, so it is derived here from the document that ships,
    # on every row, after every path has had its say. The counter is printed and published either way.
    _has_fix = correct_has_from_the_document(index_rows, docs)
    print('has vs the document: %d claim(s) disagreed (%s); %d corrected from the document, %d given the '
          'not_read_this_cycle reason because nothing stated why, %d coverage cell(s) read off the corrected claim'
          % (_has_fix['mismatches']['count'],
             ', '.join('%s %d' % kv for kv in sorted(_has_fix['mismatches']['by_field'].items())) or 'none',
             _has_fix['corrected'], _has_fix['reasons_written'], _has_fix['coverage_recomputed']))
    # The states are a function of two maps on the row, so a cell that disagrees with them is not a judgement call:
    # the row says the block is there and its own map says it is not. Rewritten here rather than refused: the truth
    # is computable, and a guard that stops the whole lane to report one cell has stopped 1,062 correct rows too.
    # The number is printed and published, so the path that produced it is still chased - without the feed going dark.
    _cov_mismatch = coverage_vs_has_mismatches(index_rows)
    print('coverage vs the maps: %d cell(s) disagreed%s, %d rewritten from the maps'
          % (_cov_mismatch['count'],
             '' if not _cov_mismatch['count']
             else ' (%s)' % ', '.join('%s %d' % kv for kv in sorted(_cov_mismatch['by_field'].items())),
             _cov_mismatch['corrected']))

    print('coach_names_from_blocks: %d coach name(s) taken from the team block, %d refused because the block names a '
          'different coach' % (_coach_filled, _coach_refused))
    print('no_kickoff: %d absent field(s) renamed from not_probed on fixtures the centre lists with no kickoff time'
          % no_kickoff_renamed)

    # 2026-12-11 (parent 18:19): two letters the app font does not draw are written into names all over this tree -
    # ک and ی are the same two letters as ك and ي on a Persian keyboard, so normalising them changes no word. گ and چ
    # are different letters, so they are left exactly where they are: turning one into غ or تش is a decision about a
    # name, and a name decision belongs in a table with evidence, not in a pass.
    _glyph_before, _glyph_after, _glyph_changed = {}, {}, 0
    for _mk, _doc in docs.items():
        if not isinstance(_doc, dict):
            continue
        _res = arabic_fields.normalise_arabic_letters(_doc)
        for _k, _v in (_res['before'] or {}).items():
            _glyph_before[_k] = _glyph_before.get(_k, 0) + _v
        for _k, _v in (_res['after'] or {}).items():
            _glyph_after[_k] = _glyph_after.get(_k, 0) + _v
        _glyph_changed += _res['changed_strings']
    print('arabic_chars_without_glyph: before %s -> after %s (%d string(s) rewritten over %d document(s))'
          % (json.dumps(_glyph_before, ensure_ascii=False), json.dumps(_glyph_after, ensure_ascii=False),
             _glyph_changed, len(docs)))

    # 2026-12-11 (parent 18:17): the lineup is a block the index never named, and 232 lineup files sit on fixtures
    # the index does not carry - a published file nothing reads. Every row now states whether it has one, and a row
    # that does not says so with the read-act token: nobody has read a lineup for it, which is not a source saying
    # there is no lineup.
    _reach = details_reachability(index_rows, {m.get('match_key') for m in (center.get('matches') or [])})
    print('details_reachability: %d file(s) looked at, %d reachable from the centre, %d rekey, %d out of scope, '
          '%d unexplained' % (_reach['rows_looked_at'], _reach['reachable'], _reach['rekey'],
                              _reach['out_of_scope'], _reach['unexplained']))
    _lineup_keys, _lineup_with_rows, _lineup_files = lineup_keys()
    _lineups_stated = 0
    for _mk, _row in index_rows.items():
        _has = _row.get('has') if isinstance(_row.get('has'), dict) else {}
        _has['lineups'] = _mk in _lineup_with_rows
        _row['has'] = _has
        _lineups_stated += 1
        if _has['lineups'] or (_row.get('absent') or {}).get('lineups'):
            continue
        if _mk in _lineup_keys:
            # the file exists and states nobody: the source has no XI for this fixture, and the row says so instead
            # of saying nothing. A block that is absent for a reason is not the same as a block nobody looked for.
            _row.setdefault('absent', {})['lineups'] = 'no_starters_stated'
            _row.setdefault('absent_reason', {})['lineups'] = (
                'the lineup file for this fixture exists and states no starter on either side, so the source has '
                'no XI for it; nothing was missed here')
        else:
            _row.setdefault('absent', {})['lineups'] = 'not_probed'
            _row.setdefault('absent_reason', {})['lineups'] = (
                'no lineup file for this fixture; nobody has read a lineup for it')
    _form_full = form_full_counts(docs)
    print('lineups: %d row(s) looked at, %d have a lineup file (%d file(s) on disk, %d for fixtures this index '
          'does not carry)' % (_lineups_stated, sum(1 for r in index_rows.values()
                                                   if (r.get('has') or {}).get('lineups')),
                               _lineup_files, max(0, _lineup_files - sum(
                                   1 for r in index_rows.values() if (r.get('has') or {}).get('lineups')))))
    print('form_full: %d of %d document(s) carry five results on both sides; %d have a side empty'
          % (_form_full['form_full'], _form_full['rows_looked_at'], _form_full['one_side_empty']))
    cov_counts = coverage_counts(index_rows)
    cov_buckets = coverage_buckets(index_rows)
    for _f, _b in cov_buckets.items():
        if sum(_b.values()) != len(index_rows):
            raise SystemExit('coverage_buckets %s: %s does not add up to %d rows'
                             % (_f, _b, len(index_rows)))
    cov_reasons, cov_missing = coverage_reason_maps(index_rows, cov_counts)
    _published_conflicts = published_conflicts(index_rows)
    _stats_conflicts_recorded = sum(len((m or {}).get('stats_conflicts') or []) for m in (stats or {}).values())
    _stats_conflicts_published = sum(len(((d.get('stats') or {}).get('conflicts')) or []) for d in docs.values())

    _hoisted_team_rating = hoist_global_absent(index_rows)
    print('absent_global: %d row(s) no longer repeat the club-rating reason; it is stated once in the index'
          % _hoisted_team_rating)
    index = {
        'schema': 'match-details-index/3',
        'block': 'match_details',
        **index_stamps(center.get('updated_at')),
        'source_stamps': {'match_center.json': center.get('updated_at'),
                          'ys_match_page.json': ys_generated_at,
                          'fotmob_match_ids.json': (fotmob_map_doc or {}).get('generated_at')},
        'note': 'One file per match under match_details/. Every value carries its own source, source_url '
                'and read_at_utc in `provenance`. `absent` says why a field is missing: not_probed (no '
                'source page read for this fixture) or probed_empty (a page was read and did not carry it). '
                '`conflicts` holds both values with both sources; nothing is averaged or silently picked. '
                '`renderings` holds the same name spelled two ways where one side was built by rule. '
                'Arabic is written only when a source states it. A rule-built spelling is not published at all '
                'and is not carried on the record: a person, a player or a venue with no source-stated Arabic '
                'publishes the Latin name and name_ar_absent=not_published. The '
                'channel, commentator and satellite half belongs to the channel lane and is not here. '
                'not_published_yet says a source that owns the field was read for a fixture still to come and '
                'had not published it yet; a fixture nobody could read says not_probed, because "we did not '
                'look" is not "the source says nothing". `not_indexed` names every centre fixture this index '
                'does not carry, with the reason it is not here, so an unlisted fixture is a stated fact rather '
                'than a silence. '
                'Blocks of name_ar_generated were removed from the served documents in dbaa86ae; they carried 237 '
                'lines of provenance naming a source this repo refuses to publish (value_source_banned_was), and '
                'that evidence is in dbaa86ae^ rather than in the tree - the field is gone, so a line describing it '
                'would describe something the document no longer has. '
                'source_publication is measured: fixtures probed vs fixtures where the field was found. '
                '`coverage` says, for every block on every row, which of five states it is in: present, '
                'checked_absent (a source was read and did not carry it, or no source can state it, and the '
                'sources read are named for venue and referee), not_read_this_cycle (the fixture was read and this '
                "field's page was not read in this cycle), not_probed (no page was read for this fixture at all, "
                'so the block was never asked for) or missing (nothing states why, so it is a defect). '
                'coverage_counts adds the five up per field; only missing is a defect count. '
                'coverage_read_act_reasons says what the two not-read columns are made of, per field, because they '
                'collect every reason about the reading and a gap of ours can hide in them.',
        'centre_age_min': _centre_age,
        # 2026-12-12 16:00 Cairo: the fixtures that left this file because the centre dropped them out of scope,
        # each with the reason the centre wrote. A row that leaves cannot carry its own `absent[field]` - there is
        # no row left to read it from - so the reason is written here, and the coverage guard is handed the same
        # keys as a removal by a written rule. Without both, 257 departures read as 232 venue / 330 referee rows
        # lost silently and the guard refused the write, which is how the deep dataset stood still from 12:26:50Z.
        'out_of_scope': {
            'count': len(_dropped_out_of_scope),
            'rule': 'data/scope_dropped.json - the centre dropped the fixture for being outside the 34 followed '
                    'competitions, and this file does not read a fixture the centre does not carry',
            'rows': [dict({'match_key': _mk}, **(scope_dropped_reasons().get(_mk) or {}))
                     for _mk in sorted(_dropped_out_of_scope or ())],
        },
        'absent_global': global_absent_block(_hoisted_team_rating),
        'coverage_counts': cov_counts,
        'coverage_buckets': cov_buckets,
        # 2026-12-11 (parent 18:13): the same four states as a share, with the denominator, and the one block
        # that is not in this file's documents at all - the lineup, which lives in its own tree.
        'fields_coverage': dict(
            fields_coverage(cov_counts, len(index_rows),
                            {f: sum(1 for _d in docs.values() if document_has(f, _d))
                             for f in COVERAGE_FIELDS}),
            lineups=dict(lineups_coverage(list(index_rows)),
                         claimed=sum(1 for r in index_rows.values() if (r.get('has') or {}).get('lineups')),
                         not_read=sum(1 for r in index_rows.values() if not (r.get('has') or {}).get('lineups')),
                         rows_looked_at=len(index_rows))),
        'form_full': _form_full,
        'arabic_chars_without_glyph': {'before': _glyph_before, 'after': _glyph_after,
                                       'strings_rewritten': _glyph_changed,
                                       'rows_looked_at': len(docs),
                                       'counts': 'letters the app font cannot draw, counted in the published '
                                                 'Arabic fields before and after the pass; gaf and tcheh are '
                                                 'left to the name tables, not to this pass'},
        'has_vs_document': _has_fix['mismatches'],
        'coverage_vs_has': _cov_mismatch,
        'details_reachability': _reach,
        'coverage_absent_reasons': cov_reasons,
        'coverage_read_act_reasons': coverage_read_act_reasons(index_rows, cov_counts),
        'coverage_missing_reasons': cov_missing,
        # A conflict the stats lane recorded and this feed did not publish is a conflict the screen never sees: the
        # field draws empty and every file looks clean. The two numbers below are the only place both sides meet -
        # match_stats counts what it recorded, the documents carry what was delivered - and their difference is
        # published so a gate can hold it at zero instead of a person noticing a missing key weeks later. Measured
        # 2026-12-11 before `stats_block` carried conflicts: recorded 10, delivered 0.
        'counts': dict(counts, matches=len(index_rows), conflicts=_published_conflicts,
                       stats_conflicts_recorded=_stats_conflicts_recorded,
                       stats_conflicts_published=_stats_conflicts_published,
                       stats_conflicts_not_delivered=max(0, _stats_conflicts_recorded - _stats_conflicts_published),
                       coach_photo_only=coach_photo_only,
                       conflicts_dropped=max(0, conflicts_total - _published_conflicts),
                       renderings=sum(len(d.get('renderings') or []) for d in docs.values())),
        'source_publication': pub_summary,
        'matches': index_rows,
        'held': ({mk: {'reason': 'match_key carries no kickoff time (the source has not announced one)',
                       'detail': doc} for mk, doc in held_details.items()} if held_details else None),
        'not_indexed': not_indexed,
    }

    # 2026-12-12 (parent): this line read every entry as a four-state block, and fields_coverage gained a fifth
    # entry with a different shape (lineups: claimed / not_read / rows_looked_at). It raised KeyError: 'verified' at
    # the very end of a 21-minute run - after every page had been read and every document written - so the build was
    # thrown away by a print. The line now prints the keys each entry actually carries, in a fixed order, and assumes
    # no shape at all: a sixth entry with a third shape cannot throw the work away either.
    def _coverage_line(field, entry):
        if not isinstance(entry, dict):
            return '%s: %s' % (field, entry)
        order = ('present', 'claimed', 'verified', 'not_read', 'no_block', 'total', 'rows_looked_at', 'pct',
                 'verified_pct', 'checked_absent', 'not_read_this_cycle', 'not_probed', 'missing')
        keys = [k for k in order if k in entry] + [k for k in entry if k not in order]
        return '%s: %s' % (field, ', '.join('%s=%s' % (k, entry[k]) for k in keys))

    print('fields_coverage: ' + ' | '.join(_coverage_line(f, v) for f, v in index['fields_coverage'].items()))

    # A write that lowers a field's `present` count without moving the same
    # rows into checked_absent lost a fact; it did not find the fact wrong. Refuse and write nothing. This is the
    # guard the --only-match run needed: it took venue present 424 -> 420 and referee 374 -> 370 and left 8 rows
    # saying "no written reason", and nothing objected. A deliberate removal moves a row to checked_absent with
    # its reason, so it passes; an unaccounted drop does not.
    if write:
        _prev_idx = load(INDEX) or {}
        # 2026-12-12 16:00 Cairo: 257 documents left for fixtures the centre dropped out of scope, and the guard
        # read that as 232 venue / 330 referee / 209 round rows lost with no written reason - so it refused the
        # write and the whole deep dataset stood at 12:26:50Z for an hour and a half. The removal IS a written
        # rule: every key is in `data/scope_dropped.json` with its competition and its reason. `coverage_lost`
        # already accounts for exactly that case (`ghosts_dropped`, "this build removed it by a written rule");
        # the drop simply never told it. The 109 referee rows carrying `no_source` passed the same guard because
        # their reason was written where it is read - same guard, same file, one field.
        # 2026-12-12 (parent): a fixture that finished and has left the read window stops producing a document,
        # so its row leaves the index and the guard read that as coverage lost. Measured on the refusal that
        # stopped this build at 21:27Z: present fell 411 -> 202, 203 rows unexplained. Sampled the first ten of
        # them: all ten finished, all ten kicked off 322 to 325 hours earlier, none inside the six-hour window.
        # The rule is that narrow and no wider - a row still inside the window whose document disappeared is a
        # builder defect and stays unexplained, which is the whole point of writing the condition down.
        _after_window = set()
        for _mk, _pr in ((_prev_idx.get('matches') or {}) if isinstance(_prev_idx, dict) else {}).items():
            if str((_pr or {}).get('status') or '').strip().lower() != 'finished':
                continue
            if not in_refresh_window(_pr):
                _after_window.add(_mk)
        _rule_dropped = {}
        for _k, _v in (ghosts_dropped or {}).items():
            _rule_dropped[_k] = _v if isinstance(_v, dict) else {'read': dict(CENTRE_READ)}
        for _k in list(_dropped_out_of_scope or ()) + list(_after_window or ()):
            _rule_dropped.setdefault(_k, {'read': dict(CENTRE_READ)})
        if _after_window:
            print('coverage: %d row(s) left the index as dropped_after_the_window - finished, and outside the '
                  '%d-hour read window' % (len(_after_window), REFRESH_WINDOW_HOURS))
        _lost = coverage_lost(_prev_idx, index, _rule_dropped, CENTRE_READ.get('read_at'))
        # its own flag, not the --only-match one: saying "I mean to rewrite the whole index" is not the same
        # as saying "I mean to lose coverage", and the first must not silence the second.
        if _lost and '--i-know-coverage-drops' not in sys.argv:
            print('REFUSED write: coverage lost without a written reason %s: nothing written'
                  % json.dumps(_lost, ensure_ascii=False))
            return 3

    # one funnel for every document that reaches disk: a value and a reason it is missing never both stand,
    # whichever branch built the row (read, carried, or stopped).
    def _document_passes(_mk, _doc):
        """Every rule that runs on the document that ships, in one place, so no branch can skip it."""
        # 2026-12-11: without this the counter is a local of this nested function and the += below raises
        # UnboundLocalError on the first document. bb62188e wrote that line and it never ran once, because the
        # NameError beside it killed the build first - two bugs in one commit, the second hidden by the first.
        nonlocal star_portraits_attached, star_rows_from_365
        withhold_contradicted_block(_doc, _mk, fotmob_map, cited_audit)
        strip_build_stamps(_doc)
        cleared = len(stop_names_a_field_the_document_publishes(_doc))
        cleared += len(stop_names_only_losses(_doc))
        cleared += len(stop_reasons_explain_its_fields(_doc))
        rejected = len(reject_non_field_names(_doc, published_doc(_mk)))
        stale_absent_dropped(_doc, _doc.get('absent'))
        cleared += drop_internal_stop_markers(_doc)
        # 2026-12-11 (parent 12:21Z): a carried head-to-head block takes the provenance the feed carries for it.
        # Measured on 2026-12-14|18:00|ys:101745|ys:139526: the published block carried its row, `source:
        # match_h2h.json`, and source_url null / read_at_utc null, while the feed entry for the same key carried
        # https://www.fotmob.com/match/5996785 read at 12:03:08Z. The document was carried, not rebuilt, and a
        # carried document keeps its old block - so a citation the feed has held since the copy line landed never
        # reached the screen. A head-to-head that says where its rows came from and not which page is the one
        # question a reader asks of it, so the two fields are filled here and nothing else about the block moves.
        if carry_h2h_provenance(_doc, (h2h or {}).get(_mk)):
            cleared += 1
        _goals_filled = goals_from_the_centre(_doc, _centre_by_key.get(_mk))
        if _goals_filled:
            cleared += 1
        # Owner 2026-12-13 (parent): a finished match with no lineup said nothing about it. Measured on the served
        # set: 275 of them, and every one has a lineup file that states no starter - the source has no XI. The
        # document now says that in the same write the absence is decided, never in a later pass.
        if not ((_doc.get('lineups') or {}).get('home') or (_doc.get('lineups') or {}).get('away')):
            _ab = _doc.get('absent') if isinstance(_doc.get('absent'), dict) else None
            if _ab is not None and not _ab.get('lineups'):
                if _mk in _lineup_with_rows:
                    pass
                elif _mk in _lineup_keys:
                    _ab['lineups'] = 'no_starters_stated'
                    _doc.setdefault('absent_reason', {})['lineups'] = (
                        'the lineup file for this fixture exists and states no starter on either side, so the '
                        'source has no XI for it; nothing was missed here')
                else:
                    _ab['lineups'] = 'not_probed'
                    _doc.setdefault('absent_reason', {})['lineups'] = (
                        'no lineup file for this fixture; nobody has read a lineup for it')
        _score_verdict = drop_an_unverified_score(_doc, _centre_by_key.get(_mk))
        if _score_verdict == 'dropped':
            cleared += 1
        _from_goals = score_from_the_goals(_doc, _centre_by_key.get(_mk))
        if _from_goals == 'filled':
            cleared += 1
        SCORE_VERDICTS[_score_verdict or 'untouched'] += 1
        cleared += drop_banned_player_numbers(_doc)
        # Owner 2026-12-12: a side of `teams` that carries a crest and no club name says why, on the documents this
        # build builds AND the ones it carries - the carried ones reach this funnel for exactly this reason. The name
        # is the key the coach and the Arabic name hang off, and 77 served sides said nothing at all about why theirs
        # was missing.
        _tname_rec = _centre_by_key.get(_mk) or {}
        for _tname_side in ('home', 'away'):
            _tname_tid = _tname_rec.get('%s_team_id' % _tname_side)
            cleared += name_the_missing_team_name(_doc, _tname_side, _tname_tid,
                                                  (team_blocks or {}).get(str(_tname_tid or '')) or None)
        star_rows_from_365 += star_block_from_365(_doc)['rows']
        star_portraits_attached += attach_star_photo_from_lineup(_doc)
        tokenised = tokenise_reason_values(_doc)
        return cleared, rejected, tokenised

    for _mk, _doc in docs.items():
        _cleared, _rejected, _tokenised = _document_passes(_mk, _doc)
        stops_cleared += _cleared
        stop_names_rejected += _rejected
        reasons_tokenised += _tokenised
        unwitnessed_refused += len(_doc.get('unwitnessed_return_refused') or {})
    # A carried row keeps the file the last build wrote, and that file never passes the funnel again - so every rule
    # in it stops reaching the row the day it is carried. The file is what ships, so a carried document is put
    # through the same passes here and handed to the write loop when a pass changed something: nothing is published
    # that the funnel has not seen, and a document no pass touched is not rewritten.
    carried_through_funnel = 0
    for _mk in carried:
        if _mk in docs:
            continue
        _doc = published_doc(_mk)
        if not isinstance(_doc, dict):
            continue
        _before = json.dumps(_doc, sort_keys=True, ensure_ascii=False)
        _cleared, _rejected, _tokenised = _document_passes(_mk, _doc)
        # the conflict is recorded on the stats row after this document was built; a carried document is the only
        # place it can still land, and it is written here or not at all.
        if json.dumps(_doc, sort_keys=True, ensure_ascii=False) == _before:
            continue
        stops_cleared += _cleared
        stop_names_rejected += _rejected
        reasons_tokenised += _tokenised
        docs[_mk] = _doc
        carried_through_funnel += 1
    if carried_through_funnel:
        print('funnel: %d carried document(s) carried a rule the last build did not apply; they are rewritten'
              % carried_through_funnel)
    if write:
        out = os.path.join(ROOT, OUT_DIR)
        os.makedirs(out, exist_ok=True)
        # Every file says when it was written, under its own name. `updated_at`
        # means "the data changed" and this means "this file was written", and mixing the two is how a stale file
        # comes to look fresh. A doc this cycle built is written now, so its stamp is now.
        _stamp = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
        _carried_state = {'docs': 0}
        _wrote = set()
        _corrected_docs = set()
        _banned_refs = _banned_docs = 0
        _dropped_docs = []
        # strip_generated_names returns four counters and this was a fixed three, so the first document raised
        # KeyError: 'marker' and the run died after every row had been built. It is counted from what the function
        # returns now, so a fifth counter cannot kill the publish the day it is added.
        _strip_total = {'venue': 0, 'city': 0, 'parked': 0, 'marker': 0}
        _city_total = {'filled': 0, 'absent': 0}
        _star_total = {'asked': 0, 'filled': 0}
        _refused = []
        for mk, doc in docs.items():
            # A document whose key states one kickoff and whose own kickoff_utc
            # states another is not written at all. The gate finds the files already on disk that contradict
            # themselves; this stops new ones from existing. The key's own time may be NA - that is an unknown
            # time, not a disagreement - and a document with no kickoff_utc has nothing to disagree with.
            _kd, _kt = (str(mk).split('|') + ['', ''])[:2]
            _ko = str(doc.get('kickoff_utc') or '')
            if _kt and _kt.upper() != 'NA' and _ko and (_kd != _ko[:10] or _kt != _ko[11:16]):
                _refused.append({'match_key': mk, 'key_date': _kd, 'key_time': _kt, 'kickoff_utc': _ko})
                _rr = index_rows.get(mk)
                if isinstance(_rr, dict):
                    _rr['key_time_mismatch'] = {
                        'key_date': _kd, 'key_time': _kt, 'kickoff_utc': _ko,
                        'rule': 'the key carries one kickoff and the document carries another, so the document is '
                                'not written and nothing is published for this row from it'}
                continue
            # Two different questions, two different fields. `read_at_utc` inside provenance says when this value
            # was last seen, and it moves on every read. `value_changed_at` says when what the page states became
            # this, and it moves only when the values actually change - a row read five times with the same lineup
            # has been seen five times and has changed none.
            _city = apply_city_names(doc)
            _country = apply_country_names(doc)
            _reason = ensure_name_ar_reason(doc)
            _city_total['absent'] += _reason['written']
            _city_total['filled'] += _country['filled']
            _city_total['absent'] += _country['absent']
            _city_total['filled'] += _city['filled']
            _city_total['absent'] += _city['absent']
            _strip = strip_generated_names(doc)
            for _k, _n in _strip.items():
                _strip_total[_k] = _strip_total.get(_k, 0) + _n
            _prior_doc = published_doc(mk)
            _now_values = published_values(doc)
            _was_values = published_values(_prior_doc)
            if isinstance(_prior_doc, dict) and _prior_doc.get('value_changed_at') and _was_values == _now_values:
                doc['value_changed_at'] = _prior_doc['value_changed_at']
            elif _was_values is not None and _was_values != _now_values:
                doc['value_changed_at'] = _stamp
                if mk in refreshed_keys:
                    refresh_changed += 1
                if mk in final_keys:
                    final_changed += 1
            _seen = [_epoch(v) for k, v in (field_values(doc) or {}).items()
                     if str(k).endswith('read_at_utc')]
            _seen = [x for x in _seen if x]
            if _seen and isinstance(index_rows.get(mk), dict):
                index_rows[mk]['last_read_at'] = time.strftime('%Y-%m-%dT%H:%M:%SZ',
                                                               time.gmtime(max(_seen)))
            # the final read is stamped whether or not it found anything: the stamp is what keeps the window to one
            # read per row, and an empty read still counts as the read this row was due.
            if mk in final_keys and isinstance(index_rows.get(mk), dict):
                index_rows[mk]['final_read_at'] = _stamp
            # 2026-12-10: last thing before the write, so it sees the list that would actually ship - a fresh
            # block, a carried one, or a merge of both.
            doc = drop_goals_that_contradict_the_score(doc, rec, index_rows.get(mk))
            # A row carried from an earlier build was written by a build that chose the field by which one had
            # room, so the script rule has to reach it here as well as on a rebuilt row: the value moves to the
            # field for the script it is written in, or the field it should not be in is emptied with a reason.
            a_field_states_the_language_it_is_in(doc)
            # the map grows between builds and a carried star block never asked again: ask on the document that ships
            _stars = a_star_row_asks_the_map_again(doc, player_names_ar)
            _star_total['asked'] += _stars['asked']
            _star_total['filled'] += _stars['filled']
            # A block the published document already carried was not read this cycle, and one of them still says
            # the day the ys file was built as if it were the day its page was read. The stamp is not a read time
            # and cannot be left standing, and it is not this build's to replace: the block says where it came from
            # instead, and the value keeps the source it actually has.
            a_header_date_is_not_a_read_time(doc, ys_doc.get('ingested_at'), (published_doc(mk) or {}).get('written_at'))
            # The centre no longer carries the referee, so a name carried here from an earlier build must
            # say how old its reading is rather than arrive looking read for this one.
            settle_referee_reading(doc, _stamp)
            a_referee_with_no_arabic_name_says_why(doc, _centre_by_key.get(mk))
            doc['h2h'] = h2h_block_stated(doc.get('h2h'))
            apply_form_absence(doc)
            # the same clock rule, on the document rather than on the build: a carried team block never passes
            # through team_info_block again, so the block it carries is the one that would ship
            drop_past_next_match(doc)
            decode_entities_once(doc)
            # A sentence an earlier build wrote describes a check this build did not run, so it is restated from
            # the facts on the row or it goes - a stale reason is not a reason this build can stand behind.
            rederive_carried_reasons(doc)
            # On the document that ships, whichever path assembled it: a stopped row carries the previous copy,
            # and a retirement applied only where the row is rebuilt leaves the carried copies - most of the tree -
            # still publishing the block.
            retire_a_block_with_no_permitted_source(doc)
            follow_the_centres_round_withdrawal(doc, rec)
            # Last, so it sees the document that ships: the oldest read behind anything on this row, and the fields
            # that carry a value without saying when it was read.
            stamp_data_as_of(doc)
            doc['written_at'] = _stamp
            # last thing before the write, on the document that ships: a removal record this build reads back as
            # a value stops the row for a field that never existed, and the record of that stop deepens it.
            collapse_self_referential_stop_records(doc)
            # 2026-12-11 (parent): the naming rule and its reason, on the document that ships rather than on the
            # row this build assembled - a carried team block is the copy the previous build wrote.
            _settled = settle_city_and_country_names(doc)
            _city_total['filled'] += _settled['filled']
            _city_total['absent'] += _settled['absent']
            # Last thing before the write, on the document that ships: a reference to a page this lane may not
            # read is recorded on the row, not erased and not left standing. The carried copies below go through
            # the same function - a record applied only where the row is rebuilt leaves most of the tree
            # publishing the old shape.
            _moved = a_forbidden_source_is_recorded_not_erased(doc)
            # A goal whose scorer is not in either squad is a name nobody can check, and it shipped: the served
            # document 2026_12_10_17_45_ys_9752_ys_7758 published "محمد ابو فاني" at 60' for a match whose own
            # `players` list does not contain him and whose source says 34' and 90+2. The squad is the full list in
            # `players`, not the predicted eleven in `lineups`: measured over 666 served documents, 1,988 of 2,098
            # named goals are absent from the predicted XI, because a substitute scores, and rejecting those would
            # be worse than the fault. A name absent from the full list falls back to the team and says why.
            _off = drop_goals_named_outside_the_squad(doc)
            if _off:
                _goals_off_squad['rows'] += len(_off)
                _goals_off_squad['docs'] += 1
            _name = slug(mk) + '.json'
            # the block is removed before the assert, so the assert only ever sees a shape the record did not
            # reach. Whatever it still catches is this document's own problem: it is dropped and named, and the
            # rest of the feed publishes. One row never stops the feed.
            # the proved correction lands on the document that ships, after every reader has written its number
            if apply_a_proved_correction(doc, _CORRECTIONS.get(mk)):
                _corrected_docs.add(mk)
            strip_banned_source_blocks(doc)
            try:
                no_forbidden_source_survives_the_record(doc, _name)
            except publish_guard.BannedSource as _bs:
                _dropped_docs.append({'file': _name, 'reason': str(_bs)[:300]})
                continue
            if _moved:
                _banned_refs += len(_moved)
                _banned_docs += 1
            # The blocks this build does not own, back as the published copy has them (owner 2026-12-17).
            _carried_blocks = carry_state_blocks(doc, _prior_doc)
            if _carried_blocks:
                _carried_state['docs'] += 1
                for _cb in _carried_blocks:
                    _carried_state[_cb] = _carried_state.get(_cb, 0) + 1
            _wrote.add(_name)
            with open(os.path.join(out, _name), 'w', encoding='utf-8') as f:
                json.dump(doc, f, ensure_ascii=False, indent=1)
        # A file the centre does not key for its fixture is not the served row, and
        # it says so: `shadowed_by` is the key the centre carries, `shadowed_reason` says why this one loses. A
        # file this cycle did not rebuild keeps the write time its content landed at, read off the file itself -
        # stamping it "now" would make a frozen file report itself as fresh, which is the defect the stamp exists
        # to expose. Files with no fixture identity are left alone: nothing can be said about them yet.
        _centre_key = {}
        _centre_teams = {}
        _centre_time = {}
        _centre_rows = {}
        for _r in (center.get('matches') or center.get('rows') or []):
            _k = _r.get('match_key') or _r.get('key')
            if not _k:
                continue
            _ko = str(_r.get('kickoff_utc') or '')
            _centre_time[_k] = _ko
            _centre_rows[_k] = _r
            _centre_key[(_r.get('kickoff_utc'), _r.get('home_ar'), _r.get('away_ar'))] = _k
            # the day comes from the centre's own key, not from its kickoff: a key can carry NA as the time and
            # still be the centre's row for that day, and a file dated 17:00 is then the one that has to move.
            _kdate = str(_k).split('|')[0]
            if _kdate and _r.get('home_ar') and _r.get('away_ar'):
                _centre_teams.setdefault((_kdate, frozenset([_r.get('home_ar'), _r.get('away_ar')])),
                                         []).append(_k)
        _stamped = _shadowed = 0
        # The two name tables are read once here: the settle pass below runs on every document this build did not
        # rebuild, and a file read per document would be 1450 reads for two 200 row files.
        _city_table = load_city_ar()
        _country_table = load_country_ar()
        for _fn in sorted(os.listdir(out)):
            if not _fn.endswith('.json') or _fn in _wrote:
                continue
            _p = os.path.join(out, _fn)
            try:
                with open(_p, encoding='utf-8') as f:
                    _d = json.load(f)
            except (ValueError, OSError):
                continue
            _changed = False
            if not _d.get('written_at'):
                _d['written_at'] = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(os.path.getmtime(_p)))
                _d['written_at_source'] = ('the file mtime: this is when its content landed on disk, and this build '
                                           'did not rewrite it')
                _changed = True
                _stamped += 1
            _ident = (_d.get('kickoff_utc'), _d.get('home_ar'), _d.get('away_ar'))
            _mk = _d.get('match_key')
            _win = _centre_key.get(_ident)
            _why = None
            if _win and _mk and _mk != _win:
                _why = ('the centre keys this fixture (%s, %s x %s) as %s, not %s: this file is not the served row, '
                        'it keeps its content and says which key covers the fixture'
                        % (_ident[0], _ident[1], _ident[2], _win, _mk))
            elif not _win and _mk and _d.get('home_ar') and _d.get('away_ar'):
                # The centre is the time authority. Two files can describe one
                # fixture without sharing a kickoff: one carries no time at all, or the two disagree on the minute.
                # Neither is a twin by identity, and leaving them unlabelled leaves two rows claiming one fixture.
                # The match is made on the key's own date plus the two team names, and only when the centre keys
                # exactly one fixture that way: an ambiguous day is named as ambiguous, never guessed.
                _kdate = str(_mk).split('|')[0]
                _cands = _centre_teams.get((_kdate, frozenset([_d.get('home_ar'), _d.get('away_ar')]))) or []
                if len(_cands) == 1 and _cands[0] != _mk:
                    _win = _cands[0]
                    _ctime = str(_centre_time.get(_win) or '')
                    _mytime = str(_d.get('kickoff_utc') or '')
                    if _mytime and _ctime and _mytime == _ctime:
                        _why = ('the same fixture written twice with the two sides the other way round: the centre '
                                'keys it on %s as %s (%s) and this file carries the same two teams and the same '
                                'kickoff with the sides swapped, so this file is not the served row'
                                % (_kdate, _win, _ctime))
                    elif not _mytime and not _ctime:
                        _why = ('the centre keys this fixture on %s as %s and neither file carries a kickoff time: '
                                'the centre is the authority, so this file is not the served row'
                                % (_kdate, _win))
                    elif not _mytime:
                        _why = ('this file carries no kickoff time for a fixture the centre keys on %s as %s (%s): '
                                'the centre is the time authority, so this file is not the served row'
                                % (_kdate, _win, _ctime))
                    elif not _ctime:
                        _why = ('the centre keys this fixture on %s as %s with no kickoff time, and this file says '
                                '%s: the centre is the authority, so this file is not the served row and the time '
                                'here is not adopted' % (_kdate, _win, _mytime))
                    else:
                        _why = ('the centre keys this fixture on %s as %s (%s) and this file says %s: the centre is '
                                'the time authority, so this file is not the served row; both times are recorded '
                                'here and neither is invented' % (_kdate, _win, _ctime, _mytime))
            if _win and _why and not _d.get('shadowed_by'):
                _d['shadowed_by'] = _win
                _d['shadowed_reason'] = _why
                _changed = True
                _shadowed += 1
            if a_field_states_the_language_it_is_in(_d)['moved'] or _d.get('name_language_fixes'):
                _changed = True
            if 'h2h' in _d:
                _h2h_before = json.dumps(_d['h2h'], sort_keys=True, ensure_ascii=False)
                _d['h2h'] = h2h_block_stated(_d['h2h'])
                if json.dumps(_d['h2h'], sort_keys=True, ensure_ascii=False) != _h2h_before:
                    _changed = True
            if decode_entities_once(_d):
                _changed = True
            if rederive_carried_reasons(_d):
                _changed = True
            # 2026-12-11 (parent): a carried document never passes the naming rule again, so a city inside a
            # carried block carried no Arabic name and no reason at all. The rule runs here on the copy that
            # ships, and a note the value now contradicts is taken off with it.
            _settled = settle_city_and_country_names(_d, _city_table, _country_table)
            _city_total['filled'] += _settled['filled']
            _city_total['absent'] += _settled['absent']
            if _settled['filled'] or _settled['absent'] or _settled['contradicted']:
                _changed = True
            if retire_a_block_with_no_permitted_source(_d):
                _changed = True
            if follow_the_centres_round_withdrawal(_d, _centre_rows.get(_d.get('match_key'))):
                _changed = True
            if collapse_self_referential_stop_records(_d):
                _changed = True
            _moved = a_forbidden_source_is_recorded_not_erased(_d)
            if _moved:
                _changed = True
                _banned_refs += len(_moved)
                _banned_docs += 1
            _age_before = json.dumps([_d.get('data_as_of'), _d.get('data_as_of_absent')], sort_keys=True,
                                     ensure_ascii=False)
            say_why_a_block_is_missing(_d)
            if say_why_a_referee_block_is_missing(_d):
                _changed = True
            # 2026-12-15 10:47 Cairo (parent): the funnel is the one place every shipped document passes, carried
            # ones included, and the referee pass above speaks only when it can name one of its two facts. A block
            # holding a Latin name off a host this build may not publish, with no read this cycle, fell between the
            # two and reached the index as `missing` with "no written reason" on 118 rows. It says so here.
            if referee_names_ar.state_the_block(_d):
                _changed = True
            # 2026-12-15 11:08 Cairo (parent): the index row holds a reference to `doc['absent']` taken before this
            # funnel, and several passes rebind that dict rather than write into it - so a reason the document states
            # was still published as null on the index row. Measured: 118 referee blocks on the 08:59Z index were
            # `missing` with "no written reason" while their own documents said `not_published`. The row takes the
            # one field its document states, and only when the row states nothing.
            _ir = index_rows.get(_d.get('match_key'))
            if isinstance(_ir, dict):
                _why = str((_d.get('absent') or {}).get('referee') or '').strip()
                if _why and not str((_ir.get('absent') or {}).get('referee') or '').strip():
                    _ir['absent'] = dict(_ir.get('absent') or {}, referee=_why)
                    _changed = True
            stamp_data_as_of(_d)
            # the last word on a banned source: whatever wrote the value, it does not leave this build published.
            if drop_a_value_whose_only_source_is_banned(_d):
                _changed = True
            if json.dumps([_d.get('data_as_of'), _d.get('data_as_of_absent')], sort_keys=True,
                          ensure_ascii=False) != _age_before:
                _changed = True
            if _changed:
                # 2026-12-15 11:40 Cairo (parent): the old ban's residue is deleted from the document before it is
                # written - the note that says a value came from a banned host is a claim about a rule that no
                # longer exists, and the placeholder itself is a word, not a value.
                publish_guard.restore_banned_source_urls(_d)
                no_forbidden_source_survives_the_record(_d, _p)
                with open(_p, 'w', encoding='utf-8') as f:
                    json.dump(_d, f, ensure_ascii=False, indent=1)
        if _stamped or _shadowed:
            print('per-match stamps: written_at added to %d file(s) this build did not rebuild, shadowed_by on %d'
                  % (_stamped, _shadowed))
        # Printed every build, at 0 as well: the number is the size of the work, and a line that only appears when
        # it is large reads as an incident instead of a count.
        print('references to a page the policy forbids: recorded on %d row(s) across %d document(s)'
              % (_banned_refs, _banned_docs))
        print('banned_source_stripped: %d block(s) and %d reference(s) removed across %d document(s), '
              'out of %d document(s) examined'
              % (_BANNED_STRIPPED['blocks'], _BANNED_STRIPPED['references'],
                 _BANNED_STRIPPED['documents'], _BANNED_STRIPPED['examined']))
        if _dropped_docs:
            print('dropped_documents: %d document(s) dropped with a written reason, the rest published'
                  % len(_dropped_docs))
            for _d in _dropped_docs[:10]:
                print('  %s: %s' % (_d['file'], _d['reason'][:160]))
        if _refused:
            print('refused to write %d document(s) whose key disagrees with their own kickoff_utc: %s'
                  % (len(_refused), json.dumps(_refused[:3], ensure_ascii=False)))
        # A ghost row that leaves the index takes its file with it. Leaving the
        # file behind would keep serving a match the index no longer carries - a served file the listing cannot
        # account for is exactly the shape the gate reads as a shadow.
        _deleted = []
        for _mk in sorted(ghosts_dropped or {}):
            _gp = os.path.join(out, slug(_mk) + '.json')
            if os.path.exists(_gp):
                os.remove(_gp)
                _deleted.append(os.path.relpath(_gp, ROOT))
        if _deleted:
            print('removed %d ghost file(s) the index no longer carries: %s'
                  % (len(_deleted), json.dumps(_deleted, ensure_ascii=False)))
        # A moved key takes its old file with it, but only once the new file is on disk: a move that did not
        # write must not leave the match with no file at all.
        _moved_old = []
        for _old, _info in sorted((ghosts_moved or {}).items()):
            if not os.path.exists(os.path.join(out, slug(_info['moved_to']) + '.json')):
                continue
            _op = os.path.join(out, slug(_old) + '.json')
            if os.path.exists(_op):
                os.remove(_op)
                _moved_old.append(os.path.relpath(_op, ROOT))
        if _moved_old:
            print('removed %d file(s) whose key moved: %s'
                  % (len(_moved_old), json.dumps(_moved_old, ensure_ascii=False)))
        # a document this build dropped is on the record, not only in the log: the index names the file and the
        # reason, so a reader of the published index can tell a document that was never built from one that was
        # built and refused.
        if _dropped_docs:
            index['dropped_documents'] = list(_dropped_docs)
        if ghosts_dropped or ghosts_missing or ghosts_moved or ghosts_blocked:
            index['ghosts'] = {
                'dropped': ghosts_dropped, 'centre_missing': ghosts_missing,
                'rekeyed': ghosts_moved, 'rekey_blocked': ghosts_blocked,
                'rule': 'a row whose two teams the centre keys on another kickoff moves to the centre key and keeps '
                        'its read; a row whose two teams the centre keys more than once, or on a key the index '
                        'already carries, is left and named; a carried row whose two teams the centre does not '
                        'carry at all is kept and marked'}
        # last thing before the write: every row, rebuilt or carried, loses a reason that describes this build's
        # own bookkeeping instead of a value a page stopped stating
        for _mk, _row in (index.get('matches') or {}).items():
            if isinstance(_row, dict):
                drop_build_mark_reasons(_row)
                # a carried row keeps the previous index entry, so the stop this build's rule no longer writes
                # has to be taken off it here as well as off a rebuilt one
                collapse_self_referential_stop_records(_row)
        # 2026-12-10 (the write loop is the last writer of a row's `has`, so the counts are read off the
        # rows again here, after it. The first pass is what built the index; this one is what the file says.
        # It runs after the reason cleanup above so nothing edits a row between these counts and the write.
        index['counts'].update(has_counts(index_rows))
        # 2026-12-15 11:20 Cairo (parent): the reason maps are summed from the rows before the funnel, and both the
        # funnel's own passes and the documents of fixtures this build did not rebuild state reasons after that
        # point. Measured on the 09:11Z index: 118 referee blocks published as `missing` with "no written reason",
        # 89 of them stating `not_published` (or the Latin-only sentence) in their own document on disk. The rows
        # take what their documents state, then the summary is summed from the rows this file writes.
        _reasons_taken = an_index_row_takes_the_reason_its_document_states(index_rows)
        print('absent reasons: %d field(s) taken from a document the index row had not heard from' % _reasons_taken)
        refresh_the_coverage_reasons(index, index_rows, coverage_counts(index_rows))
        index['carried_no_read'] = carry_mark.no_read_block(index.get('matches') or {})
        index['carried_stale'] = carry_mark.stale_block(index.get('matches') or {})
        # 2026-12-10: this file's own gate runs on a schedule, so a lane that stopped for 81 minutes was invisible -
        # the run that came back wrote a fresh file and nothing recorded that the old one was 81 minutes old. The
        # clock that carries the stall is the one the file held before this write, so the first run after a stall
        # reports it, with no cron involved.
        _centre_keys = {str(r.get('match_key') or '') for r in (center.get('matches') or []) if r.get('match_key')}
        _prev_read = str((_prev_idx or {}).get('source_read_at') or '')
        # The index ships too, and it carries the pages a withheld field was read from: three rows name a
        # `stats_withheld.cited_pages[].page_url` on a forbidden host, which is the same claim one file over.
        _moved = a_forbidden_source_is_recorded_not_erased(index)
        if _moved:
            _banned_refs += len(_moved)
            _banned_docs += 1
        publish_guard.restore_banned_source_urls(index)
        no_forbidden_source_survives_the_record(index, INDEX)
        # 2026-12-12 (parent): the mark is written where EVERY published row passes, not where the built documents
        # do - the rows it is for are exactly the ones no centre row builds a document for.
        _nic_rows, _nic_fields = mark_index_rows_the_centre_does_not_carry(
            index.get('matches') or {}, _centre_keys)
        print('not_in_centre: %d row(s), %d absent field(s) renamed on fixtures match_center.json does not carry'
              % (_nic_rows, _nic_fields))
        # the index is the second served file that carries a score, and it is written last: the correction lands on it
        # too, so one fixture cannot publish two numbers on two screens.
        _corr_index = apply_the_proved_corrections(index.get('matches') or {}, _CORRECTIONS)
        print('score corrections: %d document(s) and %d index row(s) carry a proved correction from '
              'data/score_corrections.json%s'
              % (len(_corrected_docs), len(_corr_index),
                 (' (%s)' % ', '.join(sorted(_corr_index))) if _corr_index else ''))
        with open(os.path.join(ROOT, INDEX), 'w', encoding='utf-8') as f:
            json.dump(index, f, ensure_ascii=False, indent=1)
        print('wrote %d match files + %s' % (len(docs), INDEX))
        print('generated names: stripped this cycle: ground %d | city %d | parked value %d'
              % (_strip_total['venue'], _strip_total['city'], _strip_total['parked']))
        print('city names: %d filled from data/city_names_ar.json | %d published with no_arabic_page'
              % (_city_total['filled'], _city_total['absent']))
        print('star rows: %d asked player_names_ar.json again | %d filled from it'
              % (_star_total['asked'], _star_total['filled']))
        _stall = freshness.stalled_before_write(INDEX, _prev_read)
        if _stall:
            # Pipeline parent 2026-12-10: an annotation, not a print. A 6000-line log swallows a plain line; the
            # warning annotation is lifted into the run summary where the next person actually sees it.
            print('::warning::' + _stall)
    print('centre: updated_at %s, %s min old when this index was built'
          % (_centre_stamp, _centre_age if _centre_age is not None else 'unknown'))
    report_id_proved_unread(id_proved_unread, unread)
    # Printed every build, at 0 as well - the same rule as the line above.
    print('stops that named a build stamp: %d field(s) dropped' % stamps_dropped_from_stops)
    print('build stamps removed from absent maps: %d reason(s) dropped' % stamps_dropped_from_absent)
    print('build stamps removed from match documents: %d name(s) dropped' % stamps_dropped_from_docs)
    print('365 game reads with an id taken from the row\'s own published provenance: %d' % provenance_id_reads)
    print('coaches blocks carrying a photograph and no name: %d, not counted as a coach' % coach_photo_only)
    print('stop blocks naming a value no document carries: %d name(s) rejected' % stop_names_rejected)
    print('blocks refused for returning without a witness: %d field(s) not published' % unwitnessed_refused)
    print('probed rows saying not_probed: %d left after the repair (held, not published) · %d repaired to '
          'not_read_this_cycle this cycle · %d carried rows reclassified'
          % (probed_unread_built, probed_unread_repaired, probed_unread_carried))
    if unread:
        print('nothing read yet: %d fixtures, %d of them followed and now indexed as not_probed, '
              '%d still outside the index because the feed does not follow them'
              % (unread, unread_indexed, unread - unread_indexed))
    if refresh_in_window or refresh_attempted:
        print('refresh: %d fixture(s) inside the +-%d hour kickoff window, %d re-read this cycle (%d answered '
              'with a page), %d of them changed a published value'
              % (refresh_in_window, REFRESH_WINDOW_HOURS, refresh_attempted, refresh_read, refresh_changed))
    print('final read window (last %d minutes, rows still missing a card field, once per row): %d row(s) due of %d '
          'walked, %d read, %d found a value the row did not have'
          % (FINAL_READ_MINUTES, final_rows, len(index_rows), len(final_keys), final_changed))
    if postponed_indexed:
        print('postponed fixtures published with no kickoff: %d - the centre states the postponement and its '
              'source, so the row says that instead of the fixture being absent from the index'
              % postponed_indexed)
    if id_map_should_write(resolved_now, _fixes_filled, write):
        fotmob_map_doc = id_map_written(fotmob_map_doc, fotmob_map, resolved_now, _fixes_filled)
        with open(os.path.join(ROOT, ID_MAP_FILE), 'w', encoding='utf-8') as f:
            json.dump(fotmob_map_doc, f, ensure_ascii=False, indent=1)
        print('id map: %d id(s) resolved, %d filled from %s, written to %s'
              % (resolved_now, _fixes_filled, ID_FIXES_FILE, ID_MAP_FILE))
    if id_unresolved:
        # "17 unresolved" and "101 filled" are the same sentence from two directions,
        # and only one of them says what to do next. The count is printed with the resolver's own reasons.
        _by = {}
        for _mk, _st in id_unresolved.items():
            _by[_st] = _by.get(_st, 0) + 1
        print('id map: %d fixture(s) inside the window could not be resolved and stay unresolved with a reason %s'
              % (len(id_unresolved), json.dumps(_by, ensure_ascii=False)))
    for _f in ('venue', 'referee', 'stats'):
        _c = cov_counts.get(_f) or {}
        print('coverage %s: present %d, checked_absent %d, not_read_this_cycle %d, not_probed %d, missing %d '
              'of %d -> %s_missing %d, %s_checked_absent %d'
              % (_f, _c.get('present', 0), _c.get('checked_absent', 0), _c.get('not_read_this_cycle', 0),
                 _c.get('not_probed', 0), _c.get('missing', 0),
                 len(index_rows), _f, _c.get('missing', 0), _f, _c.get('checked_absent', 0)))
    for _f in ('venue', 'referee', 'stats'):
        if cov_reasons.get(_f):
            print('coverage %s checked-absent reasons: %s'
                  % (_f, json.dumps(cov_reasons[_f], ensure_ascii=False)))
        if cov_missing.get(_f):
            print('coverage %s missing reasons: %s' % (_f, json.dumps(cov_missing[_f], ensure_ascii=False)))
    print('counts', json.dumps(index['counts'], ensure_ascii=False))
    return index


if __name__ == '__main__':
    # a refusal that only prints is not a guard: both the --only-match refusal and the coverage-drop refusal
    # return 3, and main() returns the index document on success - so only an int becomes the exit code.
    _rc = main()
    sys.exit(_rc if isinstance(_rc, int) else 0)
