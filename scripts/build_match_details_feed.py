#!/usr/bin/env python3
"""Build the deep per-match dataset the details screen reads: one file per match plus an index.

One file per match for the same reason the lineups use one: the screen opens one match, and a single
multi-megabyte document would be read by every screen on a 1 GB device.

Rules this builder keeps, because a wrong value on this screen is worse than an empty one:

* Nothing is invented, derived or averaged. Every value carries the source that stated it, its URL
  and the time it was read, field by field - not only row by row.
* A field no source published is written as absent with the reason it is absent:
    not_probed   - no source page has been read for this fixture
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
import difflib
import calendar
import json
import os
import re
import sys
import time
import calendar
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from match_identity import app_stats_key  # noqa: E402

ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = 'match_details'
INDEX = 'match_details/index.json'   # inside the served match_details/ path: fetched by path, no worker change

S_FOTMOB_MATCH = 'FotMob match page'
S_FOTMOB_TEAM = 'FotMob team page'
S_FOTMOB_H2H = 'FotMob match page (head-to-head block)'
S_FILGOAL = 'filgoal match page'
S_YS = 'ysscores match page'
S_CENTRE = 'published match_center.json'
S_STATS = 'match_stats.json'
S_EVENTS = 'match_events.json'
S_H2H = 'match_h2h.json'
S_REF_TABLE = 'data/referee_names_ar.json (curated referee Arabic table)'
S_365 = '365scores game endpoint'
G365_FILE = 'data/fixture_365_ids.json'
G365_CACHE = '.365_cache'
# Owner 2026-12-08 (parent): the id maps are a cache the build fills, not a source a person edits. The resolver's
# own file is read here (until now only build_match_stats.py read it), and a fixture the build is about to read
# without an id is resolved with the resolver's own proof and written back into the map.
ID_FIXES_FILE = 'data/fotmob_id_fixes.json'
ID_MAP_FILE = 'data/fotmob_match_ids.json'
ID_RESOLVE_WINDOW_DAYS = 10
MATCH_PAGE_URL = 'https://www.fotmob.com/match/%s'
MATCH_PAGE_CACHE = '.match_page_cache'
# Owner 2026-12-08 (parent): a provenance field that says where a name came from cannot stop at "a match page"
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


def game_365(game_id, refresh=False):
    """One 365 game, cached on disk so a fixture is read once per build rather than once per field."""
    path = os.path.join(ROOT, G365_CACHE, 'game_%s.json' % game_id)
    if not refresh and os.path.exists(path):
        try:
            with open(path, encoding='utf-8') as f:
                return json.load(f)
        except (OSError, ValueError):
            pass
    url = GAME_365_URL % game_id
    try:
        req = urllib.request.Request(url, headers={'User-Agent': UA})
        with urllib.request.urlopen(req, timeout=30) as r:
            doc = json.loads(r.read().decode('utf-8'))
    except (urllib.error.HTTPError, urllib.error.URLError, OSError, ValueError) as e:
        return {'error': '%s: %s' % (type(e).__name__, e), 'source_url': url}
    doc['_read_at_utc'] = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(doc, f, ensure_ascii=False)
    return doc


def fill_from_365(doc, game, game_id):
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
    if not (name_close(home, doc.get('home_ar')) and name_close(away, doc.get('away_ar'))):
        doc.setdefault('absent', {})['venue_365'] = (
            'the 365 game names %s x %s, not this fixture' % (home, away))
        return
    absent = doc.setdefault('absent', {})
    if not doc.get('round') and g.get('stageName'):
        doc['round'] = {'value': g['stageName'], **pv(S_365, url, read)}
        if g.get('groupName'):
            doc['round']['group'] = g['groupName']
        absent.pop('round', None)
    ven = g.get('venue') or {}
    if not doc.get('venue') and ven.get('name'):
        v = {'name_latin': None, 'name_ar': ven.get('name'), 'name_ar_source': 'source',
             'city': None, 'country': None, 'capacity': ven.get('capacity'),
             'provenance': {'name_ar': pv(S_365, url, read), 'capacity': pv(S_365, url, read)},
             'sources': [{'source': S_365, 'source_url': url, 'read_at_utc': read}]}
        if ven.get('countryCode'):
            v['country_code'] = ven['countryCode']
            v['provenance']['country_code'] = pv(S_365, url, read)
        doc['venue'] = v
        absent.pop('venue', None)
        absent['venue.name_latin'] = 'the source carries an Arabic name and a url slug only, no Latin name'
        absent['venue.city'] = 'the source gives a country id and code, not the city'
    offs = [o for o in (g.get('officials') or []) if o.get('name')]
    if not doc.get('referee') and offs:
        doc['referee'] = {'name_ar': None, 'name_ar_source': 'missing', 'name_latin': offs[0]['name'],
                          'provenance': {'name_latin': pv(S_365, url, read)},
                          'sources': [{'source': S_365, 'source_url': url, 'read_at_utc': read}]}
        absent.pop('referee', None)
        absent['referee.name_ar'] = ('the source gives the referee in Latin script only; '
                                     'no Arabic name is invented')
    if g.get('statusText'):
        doc['status_365'] = dict(pv(S_365, url, read), value=g['statusText'])
        if g.get('statusId') is not None:
            doc['status_365']['status_id'] = g['statusId']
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

    return {'stadium': (stadium or {}).get('name') if isinstance(stadium, dict) else stadium,
            'referee': (referee.get('text') or None),
            'coach_home': coach('homeTeam'), 'coach_away': coach('awayTeam')}


def match_page(fotmob_id, refresh=False):
    """One FotMob match page, parsed from its own JSON and cached on disk like the 365 game read.

    Why this page and not the team page: the team page answers "who coaches this team now", which is the right
    answer for a fixture still to come and the wrong one for a match played three weeks ago. Only the page about
    the match itself knows who was in charge that day, which ground it was played at and who refereed it.
    """
    path = os.path.join(ROOT, MATCH_PAGE_CACHE, 'page_%s.json' % fotmob_id)
    if not refresh and os.path.exists(path):
        try:
            with open(path, encoding='utf-8') as f:
                return json.load(f)
        except (OSError, ValueError):
            pass
    url = MATCH_PAGE_URL % fotmob_id
    try:
        req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept-Language': 'ar,en'})
        with urllib.request.urlopen(req, timeout=30) as r:
            html = r.read().decode('utf-8', 'replace')
    except (urllib.error.HTTPError, urllib.error.URLError, OSError, ValueError) as e:
        return {'error': '%s: %s' % (type(e).__name__, e), 'source_url': url}
    doc = parse_match_page(html)
    doc['source_url'] = url
    if doc.get('error'):
        return doc
    doc['read_at_utc'] = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(doc, f, ensure_ascii=False)
    return doc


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


def fill_from_match_page(doc, page):
    """Fill what a page about this match states, and label the coach route.

    Called for a fixture already played, where this match's lineup is the only source that knows who was in
    charge that day. A field the row already states is kept, except the coach: a played fixture re-derives him
    here, and the name this replaces stays on the record under `superseded` with its own source rather than
    being deleted. A field the page does not carry says probed_empty, because the page that owns it has now been
    read for this fixture.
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
    for side, name in (('home', page.get('coach_home')), ('away', page.get('coach_away'))):
        if not name:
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
    for fname in ('venue', 'referee', 'coaches'):
        if not doc.get(fname):
            absent[fname] = 'probed_empty'
    return doc


def played(rec):
    """Whether this fixture has been played, so statistics can exist for it at all.

    Owner 2026-12-07 (parent): the return leg of a tie was published with has.stats true while it was still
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

    Owner 2026-12-07 (parent): stats_filed_under was the right idea and it was only on statistics. A url says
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


def stop_reason(field, absent, reads):
    """What happened to one stopped field, in words rather than the field's own name.

    Owner 2026-12-08 (parent): `reasons: {referee.country: null}` is not a reason, it is the field name repeated,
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
    if state == 'probed_empty':
        return 'the page that states %s was read this cycle and did not carry it (read: %s)' % (field, read_txt)
    if state == 'not_probed':
        return 'no page that states %s was read this cycle (read: %s)' % (field, read_txt)
    return ('this build rebuilt %s and had no value at this path; the sources read this cycle (%s) do not state '
            'it' % (owner, read_txt))


def stopped_row(prev_row, stopped, absent, centre_facts=None, reads=None):
    """The row that stands when a build cannot restate a published field: the last published row, plus why.

    Owner 2026-12-07 (parent): the row says WHY each field went, from this build's own absence record, so a
    gate can tell a correction (absent: not_played) from a loss (a page was read and had nothing). Without the
    reasons every drop looks the same and the gate learns to ignore all of them.
    Owner 2026-12-08 (parent): a stop holds back the field it cannot prove, not the facts the centre states every
    cycle. Status, score and kickoff come from the centre and publish even when the row is stopped.
    """
    fields = list((stopped or {}).get('fields') or [])
    row = dict(prev_row or {},
               stopped=dict(stopped or {}, reasons={f: stop_reason(f, absent, reads) for f in fields}))
    row.update(centre_facts or {})
    return row


def carry_h2h_labels(doc, prev_doc):
    """A head-to-head meeting keeps the Arabic competition label the last build published for it.

    Owner 2026-12-08 (parent): 28 rows were frozen because a meeting's league had no Arabic name in
    build_match_h2h_ar.MAP on this cycle, so `h2h.matches.#.competition_ar` went missing and the stop rule held
    the whole page. The label is not a number that can drift: the same meeting, the same league, the same word.
    It is carried as it was, and the row says it was carried.
    """
    new_rows = (doc.get('h2h') or {}).get('matches') or []
    old_rows = ((prev_doc or {}).get('h2h') or {}).get('matches') or []
    if not new_rows or not old_rows:
        return 0
    known = {}
    for r in old_rows:
        if r.get('competition_ar'):
            known[(r.get('utc'), r.get('home_ar'), r.get('away_ar'))] = r['competition_ar']
    carried = 0
    for r in new_rows:
        if not r.get('competition_ar'):
            label = known.get((r.get('utc'), r.get('home_ar'), r.get('away_ar')))
            if label:
                r['competition_ar'] = label
                r['competition_ar_carried'] = True
                carried += 1
    return carried


NESTED_META = ('absent', 'dropped', 'stopped', 'key_mismatch', 'conflicts', 'renderings', 'has', 'coverage',
               'probed', 'stats_filed_under', 'carried_forward')
NESTED_NOT_A_VALUE = ('provenance', 'sources', 'source', 'source_url', 'read_at_utc', 'source_key',
                      'name_ar_source', 'name_ar_alternate', 'name_ar_absent', 'name_ar_generated', 'note',
                      'reason', 'reasons', 'allowed', 'fields')


def published_doc(mk):
    """The entry this build replaces, as it stands on disk, so a value that went can be named at its own path."""
    path = os.path.join(ROOT, OUT_DIR, slug(mk) + '.json')
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def field_values(doc):
    """Every value an entry publishes, by dotted field name, at any depth.

    Owner 2026-12-07 (parent): a value inside a composite field is a field too. A path through a list element has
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
            if not path or path[0] in NESTED_META:
                continue
            out['.'.join(path)] = node
    return out


def note_nested(doc, prev_doc, allow=(), reads=None):
    """A value the previous published file carried and this build cannot restate, at any depth.

    Owner 2026-12-07 (parent): the stop rule read only the top-level names, so venue.country_code could go from a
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
    # Owner 2026-12-08 (parent): a path through a list element has no field name of its own - field_values spells
    # one with '#' - so a list with fewer rows is the same field with fewer rows, not a field that went. Those
    # paths were counted as lost values: four of the eight field_dropped errors left after patch 8 were
    # `stats_flagged_fields_dropped.#`, a list that simply came back shorter.
    gone = sorted(f for f in prev
                  if f not in now and '#' not in f
                  and f.split('.')[0] not in (allow or ()) and f.split('.')[0] not in named)
    if not gone:
        return []
    # Owner 2026-12-08 (parent): a nested value that disappears needs a state at its own path, exactly as a
    # top-level one does - venue.country_code going missing is the same event as venue going missing, just
    # smaller. The sentence names the sources this cycle read and what they did not state, so the row is not
    # silent at a path it used to publish. `absent` holds it because that is where the gate reads a field's state.
    _read_txt = ', '.join(reads) if reads else 'no source at all'
    for _p in gone:
        # Owner 2026-12-08 (parent): a specific reason already written for this path stands. What may not stand is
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
    stopped = doc.setdefault('stopped', {'fields': [], 'reason': NESTED_STOP_REASON})
    stopped['fields'] = sorted(set(stopped.get('fields') or []) | set(gone))
    return gone


# The states that say nothing about why: the gate reads them as an unknown state on a field that went.
UNKNOWN_STATES = ('probed_empty', 'not_probed', 'no_source')
# What a state means, in words, for a row that carries the token and lost the sentence beside it.
DROP_STATE_REASONS = {
    'source_wrong_match': ('read from a page filed under another fixture id, so the value was removed rather '
                           'than shown; a correction, not a loss'),
    'not_played': 'the fixture has not been played, so this value cannot exist yet',
    'removed_unwitnessed': ('the previous build published this and no page read this cycle states it, so it is '
                            'not restated'),
}

NESTED_DROP_REASON = ('the previous build published these and no source read this cycle states them; nothing '
                      'here restates a value it cannot prove')
NESTED_STOP_REASON = ('a field the previous build published has no value in this build; the row is stopped and '
                      'the last published version stands')


def row_file(row, fn_rel, exists):
    """The file a stopped row names, and never a reason beside a file that is there.

    Owner 2026-12-07 (match-details lane): the stopped row is the last published row, so it carries whatever that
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


def note_dropped(doc, prev_row, allow=()):
    """Record the fields a previous build published that this one cannot prove, and never stop the cycle.

    Owner 2026-12-07 (parent): this used to raise SystemExit, so one fixture without a value stopped the whole
    run - the index and every other match with it - while the workflow kept firing every half hour. A field this
    build cannot prove is a fact about this fixture: the row is written without it, the row says which fields
    went and why, and every other fixture publishes normally.
    """
    prev_has = (prev_row or {}).get('has') or {}
    dropped = sorted(f for f in (doc.get('absent') or {}) if prev_has.get(f))
    allowed = sorted(f for f in dropped if f in (allow or ()))
    stopped = [f for f in dropped if f not in allowed]
    if dropped:
        # Owner 2026-12-08 (parent): a reason already written for these fields stands. A venue removed because it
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
        # Owner 2026-12-08 (parent): a field that reaches this list with no state at all, or with a bare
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
        # Owner 2026-12-07 (parent): a field that had a value and now has none is not published quietly. The
        # row is stopped: this build's version is not written and the last published row stands, with the
        # fields named. A correction the build can prove - statistics on a fixture that was never played - is
        # in `allow` and publishes, because there the value was wrong rather than lost.
        doc['stopped'] = {'fields': stopped,
                          'reason': 'a field the previous build published has no value in this build; the row is '
                                    'stopped and the last published version stands'}
    return stopped, allowed


def wrong_page_fields(out, cited):
    """Drop the fields read from the same wrong page as the stats block.

    Owner 2026-12-08 (parent): a wrong stadium or a wrong referee is worse than none. When the stats block was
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

    Owner 2026-12-08 (parent): "A known-wrong stats block must never publish as verified, and it must not depend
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


def carry_forward(prev_index, index_rows):
    """No entry that already exists is removed by a rebuild.

    Owner 2026-12-07 (parent): a cycle that does not rebuild an entry - the fixture left the centre, or nothing
    was read for it - keeps the last published row instead of dropping it, and the row says it was carried so a
    stale entry is visible rather than silent. The per-match file it points at is left untouched by the same rule.
    """
    carried = sorted(mk for mk in (prev_index or {}) if mk not in index_rows)
    for mk in carried:
        index_rows[mk] = dict(prev_index[mk],
                              carried_forward='this cycle did not rebuild this entry; the last published row is kept')
    return carried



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

    Owner 2026-12-07 (parent): Enzo Maresca reached the Barcelona x Manchester City row from a page filed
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

    Owner 2026-12-07 (277-row rekey): the files this screen joins (venue ref, filgoal pages, h2h, stats, events,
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
    """Compare Arabic spellings without rewriting either one."""
    if not s:
        return ''
    s = re.sub(r'[\u0640\u064B-\u0652\u0670\u06D6-\u06ED]', '', str(s))
    for a, b in (('أ', 'ا'), ('إ', 'ا'), ('آ', 'ا'), ('ى', 'ي'), ('ة', 'ه')):
        s = s.replace(a, b)
    s = re.sub(r'^(ال)?استاد\s+', '', s)
    return re.sub(r'\s+', ' ', s).strip().lower()


def same_name(a, b):
    """True when two spellings are the same name. A rule-built transliteration and a source-stated
    Arabic name rarely match character for character, so similarity decides, not equality."""
    na, nb = norm(a), norm(b)
    if not na or not nb:
        return False
    if na == nb:
        return True
    return difflib.SequenceMatcher(None, na, nb).ratio() >= 0.8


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
        if fm.get('name_ar') or fm.get('stadium_ar'):
            v['name_ar'] = fm.get('name_ar') or fm.get('stadium_ar')
            v['name_ar_source'] = fm.get('name_ar_source') or fm.get('stadium_ar_source')
            prov['name_ar'] = pv(S_FOTMOB_MATCH, url, read)
        if fm.get('city'):
            v['city'] = fm['city']
            prov['city'] = pv(S_FOTMOB_MATCH, url, read)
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
    if not v and rec.get('stadium_ar'):
        v = {'name_ar': rec['stadium_ar'], 'name_ar_source': 'source'}
        prov['name_ar'] = pv(S_CENTRE, None, None,
                             note='the page this name came from is not recorded in the centre')
        sources.append({'source': S_CENTRE, 'source_url': None, 'read_at_utc': None})
    if not v:
        return None
    for k in ('name_latin', 'name_ar', 'name_ar_source', 'city', 'country', 'capacity'):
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


def ref_ar_table():
    """The curated referee Arabic table, loaded once. It is the only place a referee's Arabic can
    come from besides a page read on the fixture itself."""
    global _REF_AR
    if _REF_AR is None:
        doc = load('data/referee_names_ar.json', {}) or {}
        _REF_AR = doc.get('entries') or {}
    return _REF_AR


def ref_ar_lookup(name_latin):
    if not name_latin:
        return None
    k = re.sub(r'[^a-z0-9\u0600-\u06FF ]+', ' ', str(name_latin).strip().lower())
    k = re.sub(r'\s+', ' ', k).strip()
    e = ref_ar_table().get(k)
    if not e or not e.get('name_ar') or e.get('state') == 'conflict':
        return None
    return e


def build_referee(rec, lu, vr, fg, yp, ymid, ys_read):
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
    if not r.get('name_ar') and yp.get('referee'):
        r['name_ar'] = yp['referee']
        r['name_ar_source'] = 'source'
        prov['name_ar'] = pv(S_YS, 'https://www.ysscores.com/ar/match/%s/x' % ymid, ys_read)
        sources.append({'source': S_YS, 'read_at_utc': ys_read})
    tab = ref_ar_lookup(r.get('name_latin')) if r else None
    if tab and (not r.get('name_ar') or r.get('name_ar_source') == 'generated'):
        if r.get('name_ar'):
            r['name_ar_generated'] = r['name_ar']
        r['name_ar'] = tab['name_ar']
        r['name_ar_source'] = tab.get('name_ar_source') or 'source'
        r['name_ar_via'] = 'data/referee_names_ar.json'
        prov['name_ar'] = pv(tab.get('source') or S_REF_TABLE, tab.get('source_url'),
                             tab.get('read_at_utc'),
                             note='stated for this referee on the page listed, carried in from the curated table')
        sources.append({'source': tab.get('source') or S_REF_TABLE, 'source_url': tab.get('source_url'),
                        'read_at_utc': tab.get('read_at_utc')})
    if not r and rec.get('referee_ar'):
        r = {'name_ar': rec['referee_ar'], 'name_ar_source': 'source'}
        prov['name_ar'] = pv(S_CENTRE, None, None,
                             note='the page this name came from is not recorded in the centre')
        sources.append({'source': S_CENTRE, 'source_url': None, 'read_at_utc': None})
    if not r:
        return None
    # NAMING RULE (parent 2026-12-07): for a person, Arabic only when a source states it. A
    # rule-built spelling ("ميتشايل أوليفير" for Michael Oliver) is an invented value, so it is kept
    # out of name_ar and left on the record as name_ar_generated for anyone who wants to see it.
    if r.get('name_ar') and r.get('name_ar_source') == 'generated':
        r['name_ar_generated'] = r.pop('name_ar')
        r['name_ar_absent'] = 'not_published'
        prov.pop('name_ar', None)
        prov['name_ar_generated'] = pv(S_FOTMOB_MATCH, fm.get('source_url') if fm else None,
                                       fm.get('read_at_utc') if fm else None,
                                       note='rule-built spelling, never shown as the name')
    r['provenance'] = prov
    r['sources'] = sources
    return r


def build_coach(fg_name, fg, tb_coach, tb, photos=None):
    """The coach named for this match beats the team page's, and Arabic stated by a source beats
    Arabic built by rule. Both stay on the record."""
    # Owner 2026-12-08 (parent): a coach is time-specific, so the route that named him is recorded. A page about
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
            if tb_coach.get('name_ar_source') == 'generated':
                # same rule as the referee: a person's Arabic name is never rule-built
                out['name_ar_generated'] = tb_coach.get('name_ar')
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
    return out or None


def form_block(form, source_url, read_at, team_ar):
    if not form:
        return None
    rows = []
    for f in form[:5]:
        home, away = f.get('home'), f.get('away')
        rows.append({
            'date': f.get('date'),
            'result': f.get('result'),
            'score': f.get('score'),
            'opponent': away if norm(home) == norm(team_ar) else home,
            'venue': 'home' if norm(home) == norm(team_ar) else 'away',
            'competition': f.get('tournament'),
            'source_url': f.get('match_url'),
        })
    if not rows:
        return None
    return {'last5': rows, 'source': S_FOTMOB_TEAM, 'source_url': source_url, 'read_at_utc': read_at}


def h2h_block(h):
    if not h or h.get('state') != 'ok' or not h.get('matches'):
        return None
    rows = [{'utc': m.get('utc'), 'home_ar': m.get('home_ar'), 'away_ar': m.get('away_ar'),
             'score_home': m.get('score_home'), 'score_away': m.get('score_away'),
             'competition_ar': m.get('league_ar')} for m in h['matches'][:10]]
    out = {'matches': rows, 'finished_matches': h.get('finished_matches'), 'source': S_H2H}
    if h.get('summary_published') and h.get('summary'):
        out['summary'] = h['summary']
    return out


def h2h_absent_reason(probed, page_published, has_h2h):
    """Why h2h has no value this cycle.

    Owner 2026-12-07 (parent): a page-h2h file the lineup lane has not published yet is not "these two have never
    met". Zero meetings and an unread source are different facts, and neither is shown as a number: no_source says
    there is no source at all this cycle, probed_empty says the page was read and carried nothing, not_probed says
    nothing read this fixture.
    """
    if has_h2h:
        return None
    if not page_published:
        return 'no_source'
    return 'probed_empty' if probed else 'not_probed'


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
        out.append({'utc': r.get('utc'), 'home_ar': home_ar, 'away_ar': away_ar,
                    'score_home': r.get('score_home'), 'score_away': r.get('score_away'),
                    'competition_ar': comp_ar})
    if not out:
        return None
    return {'matches': out[:5], 'source': raw.get('source'),
            'source_url': raw.get('source_url'), 'read_at_utc': raw.get('read_at_utc')}


def goals_block(events, scorers):
    out = []
    for e in (events or []):
        if (e.get('type') or '') not in ('goal', 'penalty_goal', 'own_goal'):
            continue
        out.append({'minute': e.get('minute'), 'team': e.get('team'), 'player_ar': e.get('player_ar'),
                    'player_photo': e.get('player_photo'), 'type': e.get('type'),
                    'assist_ar': e.get('assist_ar'), 'state': e.get('state'),
                    'source_urls': e.get('source_urls') or []})
    if out:
        return out
    for side in ('home', 'away'):
        for s in ((scorers or {}).get(side) or []):
            out.append({'minute': s.get('minute'), 'team': side, 'player_ar': s.get('player'),
                        'player_photo': s.get('photo'), 'type': s.get('type'), 'assist_ar': None,
                        'state': None, 'source_urls': []})
    return out or None


# ---- goals: one goal reported by two sources is one goal -------------------
# Owner 2026-12-08 (parent): a screen that prints four scorers under a 2-0 is worse than a screen with no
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


def goal_same_event(a, b):
    """Whether two rows can be the same goal: same side, minutes close, the same player or one unnamed."""
    if a.get('team') != b.get('team'):
        return False
    if set(a.get('source_urls') or []) & set(b.get('source_urls') or []):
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
            for u in (m.get('source_urls') or []):
                if u not in urls:
                    urls.append(u)
        best['source_urls'] = urls
        if len(cl) > 1:
            best['merged_from'] = len(cl)
        for _ in range(max(per.values())):
            out.append(dict(best))
    return out, len(goals) - len(out)


def goals_side_count(goals):
    return (sum(1 for g in (goals or []) if g.get('team') == 'home'),
            sum(1 for g in (goals or []) if g.get('team') == 'away'))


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


def stats_block(st):
    if not st or not st.get('stats'):
        return None
    rows = [{'key': s.get('key'), 'label_ar': s.get('label_ar'), 'home': s.get('home'),
             'away': s.get('away'), 'state': s.get('status'),
             'sources': [{'source': x.get('source'), 'url': x.get('url'),
                          'read_at_utc': x.get('read_at_utc'), 'home': x.get('home'),
                          'away': x.get('away')} for x in (s.get('sources') or [])]}
            for s in st['stats']]
    return {'rows': rows, 'source': S_STATS, 'read_at_utc': st.get('updated_at')}


FOTMOB_MATCH_URL = re.compile(r'fotmob\.com/match/(\d+)')


def rebuild_citations(block, proven_id):
    """Every fotmob citation comes from the map, never from the id that happened to be on the url.

    Owner 2026-12-08 (parent): "Rebuild every cited id in match_details from the map rather than from the number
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

    Owner 2026-12-08 (parent): every ysscores url in the served set was fetched and read against the fixture. A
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


def absent_reason(read_now, can_state=True):
    """Why a field is absent, told by the source that owns the field rather than by the fixture.

    Owner 2026-12-08 (parent): `probed_empty` used to mean "some page for this fixture was read", so a fixture
    with a lineup and no team page said its form page had been read and carried nothing. Three facts, apart:
      probed_empty - the page that states this field was read for this fixture, and it did not carry the field
      not_probed   - that page has not been read; a promise to read it
      no_source    - no source can state this field for this fixture at all (a fixture with no team id has no
                     team page to read, so its form can never arrive from there)
    """
    if read_now:
        return 'probed_empty'
    return 'not_probed' if can_state is None or can_state else 'no_source'


# checked_absent is a coverage statement: the row says a source-grounded reason the field cannot be shown.
# held_by_stop is not one of these: this build proved the field and did not publish it, so it counts as missing.
CHECKED_ABSENT_REASONS = ('probed_empty', 'no_source', 'removed_unwitnessed', 'not_played')


def field_state(has_value, absent_state):
    """One of present, checked_absent or missing for one block on one row.

    Owner 2026-12-08 (parent): a counter that adds "no source can ever state this" to "we read the page and did
    not fill it" stops meaning "we have a defect" and starts meaning "some rows are what they are", and then
    everyone learns to ignore it. The three states are the split: present carries a value; checked_absent means
    the row itself states a source was read and did not carry the field (probed_empty), that no source can state
    it at all (no_source), or that a value the last build published was not witnessed leaving
    (removed_unwitnessed); missing is everything else, including a page that was never read (not_probed) and a
    value this build threw away (a list that contradicts the score). Only `missing` is a defect count;
    `checked_absent` is a coverage statement and it names the sources it read.
    """
    if has_value:
        return 'present'
    if str(absent_state or '') in CHECKED_ABSENT_REASONS:
        return 'checked_absent'
    return 'missing'


def source_read(name, key, url, read_at, had):
    """One source this build read for a field, and whether that source carried the field."""
    return {'source': name, 'key': key or None, 'url': url or None,
            'read_at_utc': read_at or None, 'had': bool(had)}


def field_coverage(doc, sources=None, not_read=None):
    """The three states for every block on one row, with the sources read for the two fields the gate counts.

    The per-source list is written only where the field is not present, and only for venue and referee: those are
    the two counters the gate measures as missing, and a per-source list on all eight blocks would triple every
    match file to restate what `provenance` already says about the blocks that carry a value.
    """
    out = {}
    for fname in ('venue', 'referee', 'round', 'coaches', 'form', 'h2h', 'stats', 'goals'):
        state = field_state(bool((doc or {}).get(fname)), ((doc or {}).get('absent') or {}).get(fname))
        entry = {'state': state}
        if state != 'present' and fname in ('venue', 'referee'):
            entry['sources'] = list((sources or {}).get(fname) or [])
            entry['not_read'] = list((not_read or {}).get(fname) or [])
            entry['reason'] = ((doc or {}).get('absent') or {}).get(fname)
        out[fname] = entry
    return out


def coverage_states(coverage):
    """The compact form of the coverage block that goes in the index: field -> one word."""
    return {f: (e or {}).get('state') for f, e in (coverage or {}).items()}


def not_indexed_block(centre_rows, index_rows, held):
    """Every centre fixture the index does not carry, with the reason it is not there.

    Owner 2026-12-08 (parent): the index is the file a consumer enumerates the population from, so a fixture
    that is in the centre and absent from `matches` has to be declared instead of left as a silence. The reason
    is a sentence and it is keyed by reason, so a second class of omission (a row the build dropped, say) can
    state something different instead of borrowing this one's words. A fixture already named in `held` is not
    repeated here: held carries its own reason.
    """
    indexed = set(index_rows or {})
    held_keys = set(held or {})
    missing = sorted(r['match_key'] for r in (centre_rows or [])
                     if r.get('match_key') and r['match_key'] not in indexed
                     and r['match_key'] not in held_keys)
    return {'count': len(missing),
            'reasons': ({'no source page has been read for this fixture': missing} if missing else {})}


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

    Owner 2026-12-08 (parent): a file one lane writes and no other lane reads is the whole disease in one line.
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


def in_resolve_window(rec, now=None, days=ID_RESOLVE_WINDOW_DAYS):
    """Whether a fixture is close enough to now that resolving its id is worth a request.

    Owner 2026-12-08 (parent): the bound lives here rather than in the cron expression, because a bound that lives
    in a schedule is a bound that disappears the day somebody edits the schedule.
    """
    kick = str((rec or {}).get('kickoff_utc') or '')
    try:
        when = calendar.timegm(time.strptime(kick, '%Y-%m-%dT%H:%M:%SZ'))
    except ValueError:
        return False
    return abs(when - (now if now is not None else time.time())) <= days * 86400


def resolve_id(rec, ids, resolve_module=None):
    """Resolve one fixture's FotMob id with the resolver's own proof and write it into the map.

    Owner 2026-12-08 (parent): the proof is not re-implemented here. scripts/resolve_fotmob_ids.one() identifies a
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

    Owner 2026-12-08 (parent): this field used to carry match_center.json's stamp, so a field named updated_at
    reported the age of another file. A reader measuring whether this index was current concluded it was stale
    when it had just been rebuilt, and that mistake cost a night. updated_at is now when this file was written.
    Every stamp it derives from stays beside it under its own name and is never merged into it.
    """
    return {'updated_at': built_at or time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
            'centre_updated_at': centre_updated_at}


def main():
    write = '--write' in sys.argv
    limit = None
    only = None
    for i, a in enumerate(sys.argv):
        if a == '--limit':
            limit = int(sys.argv[i + 1])
        if a == '--only-match':
            only = sys.argv[i + 1]

    center = load('match_center.json') or {}
    rows = center.get('matches') or []
    venue_ref = (load('data/match_venue_ref.json') or {}).get('matches') or {}
    fg_pages = (load('data/filgoal_match_pages.json') or {}).get('matches') or {}
    h2h = {v['match_key']: v for v in (load('match_h2h.json') or {}).get('fixtures') or [] if v.get('match_key')}
    # the page's own head-to-head block, published by the lineup lane for every fixture it read (2026-12-07)
    page_h2h_doc = load('data/fotmob_page_h2h.json')
    page_h2h = (page_h2h_doc or {}).get('matches') or {}
    stats = {v['match_key']: v for v in (load('match_stats.json') or {}).get('matches') or []}
    events = {v['match_key']: v for v in (load('match_events.json') or {}).get('matches') or []}
    stats_id_flags_doc = load('data/stats_id_flags.json') or {}
    stats_id_flags = stats_id_flags_doc.get('matches') or {}
    # Owner 2026-12-08 (parent): the map is the proof, not a placeholder. An id is verified when the map read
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
    # Owner 2026-12-08 (parent): the ysscores urls were fetched and read one by one; this file is the record of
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
    ys_read = ys_doc.get('ingested_at')
    probe_pages = (load('data/ys_probe_pages.json') or {}).get('pages') or {}
    live = {r['match_key']: r for r in (load('match_live.json') or {}).get('rows') or [] if r.get('match_key')}
    # 2026-12-07 03:53Z: key_map is alias -> the row's current key, and the current key is the one the app
    # computes. It used to be reversed here because the centre's key was the target; it is not any more.
    stats_key_map = dict((load('match_stats.json') or {}).get('key_map') or {})
    coach_photos = (load('data/coach_photos.json') or {}).get('teams') or {}
    team_blocks = {}
    for tid, meta in ((load('team_blocks_index.json') or {}).get('teams') or {}).items():
        b = load(meta.get('file') or os.path.join('team_blocks', '%s.json' % tid))
        if b:
            team_blocks[str(tid)] = b
    lineups = {}
    ldir = os.path.join(ROOT, 'lineups')
    if os.path.isdir(ldir):
        for fn in os.listdir(ldir):
            if fn.endswith('.json'):
                d = load(os.path.join('lineups', fn))
                if d and d.get('match_key'):
                    lineups[d['match_key']] = d

    prev_index = (load(INDEX) or {}).get('matches') or {}
    g365 = load_365_ids()
    unread = 0
    docs, index_rows, publication = {}, {}, {}
    stopped_rows = []
    conflicts_total = 0

    for rec in rows:
        mk = rec['match_key']
        if only and mk != only:
            continue
        if limit and len(docs) >= limit:
            break
        comp = rec.get('competition_ar')
        pub = publication.setdefault(comp, {})
        lu_key, lu = pick_keyed(lineups, rec)
        vr_key, vr = pick_keyed(venue_ref, rec)
        fg_key, fg = pick_keyed(fg_pages, rec)
        if fg.get('error'):
            fg = {}
        ymid = str(pick(live, rec).get('ys_match_id') or '')
        yp = ys_pages.get(ymid) or {}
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
        ys_read_here = (pr.get('read_at_utc') if pr else None) or ys_read
        # Owner 2026-12-07 (parent): `probed` is a fact about the fixture, not about this cycle. Reading it from
        # this cycle's fetches alone made a row flip to not_probed when a page simply was not re-read, and it labelled
        # absent fields not_probed on rows that carried data from the centre row and the team pages, none of which
        # are in this expression. A page read once has been read, so the fact is carried forward and never lost.
        probed_now = bool(lu or vr or yp or fg or pr)
        prev_row = pick(prev_index, rec) or {}
        probed = probed_now or bool(prev_row.get('probed'))
        # Owner 2026-12-07 (gate): the index's population is the fixtures something has been read for. A fixture
        # with nothing read at all is not indexed here, because the gate measures publication per indexed record
        # and an entry whose every field is not_probed only dilutes that measure. Growing the population is a
        # decision for the owner, not something to slip into a key-move commit; an entry that already exists keeps
        # being rebuilt, so nothing that was published disappears.
        # Owner 2026-12-08 (parent): resolve an id only for a fixture this build is about to read and that has
        # none, only inside the served window, and only when nothing has been read for it yet. The resolve is
        # cached in the map, so the next cycle asks the same question once and not again.
        if (not proved_id(fotmob_map.get(mk)) and not prev_row and not (lu or vr or yp or fg or pr)
                and in_resolve_window(rec)):
            _res = resolve_id(rec, fotmob_map)
            if proved_id(fotmob_map.get(mk)):
                resolved_now += 1
            else:
                id_unresolved[mk] = _res.get('status') or 'unresolved'
        if not probed and not prev_row:
            unread += 1
            continue

        doc = {'schema': 'match-details/2', 'match_key': mk, 'kickoff_utc': rec.get('kickoff_utc'),
               'competition_ar': comp, 'competition_full_ar': rec.get('competition_full_ar'),
               'home_ar': rec.get('home_ar'), 'away_ar': rec.get('away_ar'),
               'status': rec.get('status'), 'score': rec.get('score'),
               'absent': {}, 'conflicts': [], 'renderings': []}

        # ---- competition and round: filgoal states both in one header
        fg_comp, fg_round = round_from_filgoal(fg.get('competition_round_ar'))
        if fg_round:
            doc['round'] = {'value': fg_round, **pv(S_FILGOAL, fg.get('source_url'), fg.get('read_at_utc'))}
        elif yp.get('round'):
            doc['round'] = {'value': yp['round'], **pv(S_YS, 'https://www.ysscores.com/ar/match/%s/x' % ymid, ys_read)}
        elif rec.get('round_ar'):
            doc['round'] = {'value': rec['round_ar'], **pv(S_CENTRE, None, center.get('updated_at'),
                                                           note='the page this round came from is not recorded in the centre')}
        if fg_comp and rec.get('competition_ar') and not same_competition(fg_comp, rec['competition_ar']):
            doc['conflicts'].append({'field': 'competition_ar', 'values': [
                {'value': rec['competition_ar'], 'source': S_CENTRE, 'read_at_utc': center.get('updated_at')},
                {'value': fg_comp, 'source': S_FILGOAL, 'source_url': fg.get('source_url'),
                 'read_at_utc': fg.get('read_at_utc')}]})
        elif fg_comp and rec.get('competition_ar') and fg_comp != rec['competition_ar']:
            doc['renderings'].append({'field': 'competition_ar', 'values': [
                {'value': rec['competition_ar'], 'source': S_CENTRE},
                {'value': fg_comp, 'source': S_FILGOAL, 'source_url': fg.get('source_url')}]})

        # ---- venue
        venue = build_venue(rec, lu, vr, fg, pr)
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

        # ---- referee
        ref = build_referee(rec, lu, vr, fg, yp, ymid, ys_read_here)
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
        for side, tid in (('home', rec.get('home_fotmob_id')), ('away', rec.get('away_fotmob_id'))):
            tb = team_blocks.get(str(tid)) if tid else None
            if tb and tb.get('form'):
                team_ar = rec.get('home_ar') if side == 'home' else rec.get('away_ar')
                fb = form_block(tb['form'], tb.get('source_url'), tb.get('read_at_utc'), team_ar)
                if fb:
                    doc.setdefault('form', {})[side] = fb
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
        # Owner 2026-12-07 (parent): statistics are read from this fixture's own row only. The old expression
        # took stats_key_map.get(mk) and read whatever key it pointed at, so 2026-11-29 Ahly x Deportivo took the
        # 2027-01-15 return leg's row while that leg - never played - kept has.stats true. stats_for() proves the
        # key belongs to this fixture and refuses a fixture that has not been played.
        sb, sb_key = stats_for(rec, stats, stats_key_map, mk)
        if sb:
            doc['stats'] = sb
            if sb_key != mk:
                doc['stats_filed_under'] = sb_key
            # Owner 2026-12-08 (parent): a stats block read from another match's page must not say verified.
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
            if fl:
                for _r in doc['stats'].get('rows') or []:
                    if _r.get('state') == 'verified':
                        _r['state'] = 'id_mismatch'
                doc['stats']['flagged'] = {'reason': fl.get('why'), 'cited_id': fl.get('cited_id'),
                                           'page_title': fl.get('page_title'), 'evidence': fl.get('source'),
                                           'checked_at_utc': (stats_id_flags_doc or {}).get('checked_at_utc'),
                                           'effect': 'rows that said verified now say id_mismatch'}
                doc['stats_flagged_fields_dropped'] = wrong_page_fields(doc, fl.get('cited_id'))
            doc['stats'], _cit = rebuild_citations(doc['stats'], _map_id)
            doc['stats'], _ysc = apply_ys_citation_reads(doc['stats'], ys_reads)
        gb = goals_block((pick(events, rec) or {}).get('events'), rec.get('scorers'))
        gb, merged_rows = goals_merge(gb)
        kept, goals_absent_reason = goals_reconcile(gb, rec.get('score'))
        goals_corrected = bool(goals_absent_reason)
        if kept:
            doc['goals'] = kept
            if merged_rows:
                doc['goals_merged'] = {'rows': merged_rows,
                                       'rule': 'one goal reported by two feeds is one goal; a cluster counts as '
                                               'the most any single feed reported in it'}

        # ---- absence, with the reason the source that owns the field can give
        # Owner 2026-12-08 (parent): one `probed` flag for the whole fixture let a row say a page had been read
        # when the page that states the field had never been fetched. Each field now answers for its own source.
        _hid, _aid = str(rec.get('home_fotmob_id') or ''), str(rec.get('away_fotmob_id') or '')
        _team_page = bool(team_blocks.get(_hid) or team_blocks.get(_aid))
        field_reads = {
            'venue': bool(lu or vr or fg or pr),
            'referee': bool(lu or vr or fg or yp),
            'round': bool(vr or fg or yp or pr or rec.get('round_ar')),
            'coaches': bool(fg or _team_page),
            'form': _team_page,
            'h2h': bool(h2h.get(mk) or page_h2h.get(mk) or lu),
            'stats': bool(stats.get(mk) or live.get(mk)),
            'goals': bool(events.get(mk) or live.get(mk) or rec.get('scorers')),
        }
        field_can = {'coaches': bool(fg or _team_page), 'form': _team_page}
        for fname in ('venue', 'referee', 'round', 'coaches', 'form', 'h2h', 'stats', 'goals'):
            pub.setdefault(fname, {'pages_read': 0, 'pages_with': 0})
            if field_reads[fname]:
                pub[fname]['pages_read'] += 1
            if doc.get(fname):
                pub[fname]['pages_with'] += 1
            else:
                doc['absent'][fname] = absent_reason(field_reads[fname], field_can.get(fname))
        if goals_absent_reason:
            doc['absent']['goals'] = goals_absent_reason
        if not doc.get('h2h'):
            doc['absent']['h2h'] = h2h_absent_reason(field_reads['h2h'], bool(page_h2h_doc), False)
        # ---- coverage: which sources were read for venue and referee, and what each of them did not carry
        _fm_v = lu.get('venue') or vr or None
        _cov_sources = {
            'venue': [x for x in (
                source_read(S_FOTMOB_MATCH, lu_key or vr_key,
                            lu.get('source_url') or (vr or {}).get('source_url'),
                            lu.get('read_at_utc') or (vr or {}).get('read_at_utc'),
                            (_fm_v or {}).get('name') or (_fm_v or {}).get('stadium')),
                source_read(S_FILGOAL, fg_key, fg.get('source_url'), fg.get('read_at_utc'), fg.get('venue_ar')),
                source_read(S_YS, pr_key, pr.get('source_url'), pr.get('read_at_utc'), pr.get('venue_ar')),
            ) if x['read_at_utc'] or x['url']],
            'referee': [x for x in (
                source_read(S_FOTMOB_MATCH, lu_key or vr_key,
                            lu.get('source_url') or (vr or {}).get('source_url'),
                            lu.get('read_at_utc') or (vr or {}).get('read_at_utc'),
                            lu.get('referee') or (vr or {}).get('referee') or (vr or {}).get('referee_ar')),
                source_read(S_FILGOAL, fg_key, fg.get('source_url'), fg.get('read_at_utc'),
                            fg.get('referee_ar') or fg.get('referee')),
                source_read(S_YS, pr_key, pr.get('source_url'), pr.get('read_at_utc'), pr.get('referee_ar')),
            ) if x['read_at_utc'] or x['url']],
        }
        _cov_not_read = {
            'venue': [n for n, ok in ((S_FOTMOB_MATCH, bool(lu or vr)), (S_FILGOAL, bool(fg)),
                                      (S_YS, bool(pr))) if not ok],
            'referee': [n for n, ok in ((S_FOTMOB_MATCH, bool(lu or vr)), (S_FILGOAL, bool(fg)),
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

        stamp_source_keys(doc, {S_FILGOAL: fg_key, S_YS: pr_key, S_FOTMOB_MATCH: lu_key,
                                'data/match_venue_ref.json': vr_key})
        for hit in foreign_fields(doc, rec):
            doc.pop(hit['source'], None)
            foreign.append(hit)
        if foreign:
            doc['key_mismatch'] = foreign

        # Owner 2026-12-07 (parent): the fixtures FotMob does not carry. 153 of the 495 in the centre have no
        # fotmob id at all, and this builder used to have no source for them, so their venue, referee and round
        # could only ever be absent. 365 is that source when the resolver proved a game id for the fixture; a
        # fixture with neither id says no_source, which is a different fact from probed_empty.
        has_fotmob = bool(pick(stats, rec).get('fotmob_match_id'))
        fid = pick(g365, rec)
        if not isinstance(fid, int):
            fid = None
        if fid and not (doc.get('venue') and doc.get('referee') and doc.get('round')):
            _g365 = game_365(fid)
            if _g365.get('error'):
                # Owner 2026-12-08 (parent): the second page read in this file dropped its refusal the same way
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
            fill_from_365(doc, _g365, fid)

        # Owner 2026-12-08 (parent): a coach is time-specific. The team overview page answers "who coaches this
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
                         or any(not coach_route_is_match_page(
                                ((doc.get('coaches') or {}).get(side) or {}).get('source_kind'))
                                for side in ('home', 'away')))
            if _pg_id.isdigit() and _pg_needs:
                _page = match_page(_pg_id)
                if not _page.get('error'):
                    fill_from_match_page(doc, _page)
                else:
                    # Owner 2026-12-08 (parent): a read that failed used to leave no trace at all - the caller
                    # simply did not fill, so a refusal from the source looked exactly like a page that carried
                    # nothing, and the fields it owned fell back to "no state recorded". The failure is now a
                    # state on the row and a line in the run log, so a 429 is visible instead of invisible.
                    #
                    # Do not delete this line as noise. It is the only way a non-200 from this source will ever be
                    # countable: two complete runs of this workflow were read on 2026-12-08 and carry no status
                    # code of any kind, because until now the code never wrote one.
                    _err = str(_page.get('error') or 'unreadable')[:160]
                    print('MATCH PAGE UNREADABLE %s fotmob %s: %s' % (mk, _pg_id, _err))
                    # Owner 2026-12-08 (parent): the state starts with `read_failed` because every other state in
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

        # Owner 2026-12-07 (parent): a rebuild may not turn a published field into not_probed. If this build has no
        # value for a field the previous index published, either a source lost it or a probe result was dropped -
        # both are bugs, and both must stop the build instead of quietly relabelling themselves.
        # Owner 2026-12-07 (parent): statistics and goals cannot exist for a fixture that has not been played, so a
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
        # Owner 2026-12-08 (parent): five rows went blank this way and said `probed_empty`, which reads as "a page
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
                # Owner 2026-12-08 (parent): the token alone is not an explanation. A reader that knows the
                # vocabulary looks for a sentence at absent_reason[field] or dropped_reason[field], and this row
                # carried its sentence only at dropped.reason - so it read as unexplained while being explained.
                # The sentence is written at both keys now, and the token stays for anything that counts states.
                doc.setdefault('absent_reason', {})[_f] = _why
                for _nested in ('%s.city' % _f, '%s.country_code' % _f, '%s.capacity' % _f):
                    if _nested in (doc.get('absent') or {}):
                        doc['absent'][_nested] = 'source_wrong_match'
                        doc.setdefault('absent_reason', {})[_nested] = _why
            if _gone:
                # Owner 2026-12-08 (parent): the gate reads a written reason from stopped.reasons[field],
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
                                 ('probe page', bool(pr))) if ok]
        centre_facts = {'status': rec.get('status'), 'score': rec.get('score'),
                        'kickoff_utc': rec.get('kickoff_utc')}
        _carried_labels = carry_h2h_labels(doc, published_doc(mk))
        stopped, allowed = note_dropped(doc, prev_row, allow=allow)
        # Owner 2026-12-07 (parent): the same rule at any depth, from the file this build replaces.
        stopped = sorted(set(stopped) | set(note_nested(doc, published_doc(mk), allow=allow, reads=reads)))
        # Owner 2026-12-08 (parent): every block says which of the three it is, so a counter can count defects
        # instead of adding "no source can state this" to "we failed to fill it". Computed last, because a field
        # can still change its state above (a value read from another fixture's page is removed and says so).
        doc['coverage'] = field_coverage(doc, _cov_sources, _cov_not_read)
        index_rows[mk] = {
            'competition_ar': comp, 'home_ar': rec.get('home_ar'), 'away_ar': rec.get('away_ar'),
            'kickoff_utc': rec.get('kickoff_utc'), 'status': rec.get('status'),
            'has': {f: bool(doc.get(f)) for f in ('venue', 'referee', 'round', 'coaches', 'form', 'h2h', 'stats', 'goals')},
            'has_city': bool(city),
            'absent': doc['absent'],
            'conflicts': len(doc.get('conflicts') or []),
            'probed': probed,
        }
        if doc.get('dropped'):
            index_rows[mk]['dropped'] = doc['dropped']['fields']
        # Owner 2026-12-08 (parent): the gate walks index rows and reads a written reason from dropped_reason[field]
        # or absent_reason[field]. The prose was written into the per-match file only, so a row that lost a field to
        # another fixture's page still read "source_wrong_match, no written reason" to a reader that never opens the
        # file - the row that blocked the baseline pin was exactly that. The reason is mirrored here, where the
        # reader looks, and the per-match file keeps its own copy.
        for _rk in ('dropped_reason', 'absent_reason'):
            if doc.get(_rk):
                index_rows[mk][_rk] = doc[_rk]
        # Owner 2026-12-07 (parent): the index always says how many values on this row came from another
        # fixture's page. A field written only when it has something to say cannot be told apart from a field the
        # builder stopped writing, so 0 has to be a real 0.
        index_rows[mk]['key_mismatch'] = mismatch_keys(doc)
        # Owner 2026-12-07 (match-details lane): the entry names the file this build writes for it, from the same
        # slug() the write loop uses. The lineups listing is not the record of this directory: it spells most
        # fixtures with hashed team ids, so a keyed lookup there reports "no file" for matches that have one.
        fn_rel = os.path.join(OUT_DIR, slug(mk) + '.json')
        index_rows[mk]['file'] = fn_rel
        if stopped:
            # Owner 2026-12-08 (parent): the stopped row publishes the centre's facts. A missing referee country
            # froze a status, a score and a timestamp that were never in doubt; the field goes, the facts stay.
            _base = published_doc(mk) or {}
            _kept = dict(_base) if _base else {k: v for k, v in doc.items() if k not in ('dropped', 'stopped')}
            _kept.update(centre_facts)
            # Owner 2026-12-08 (parent): a stop holds back the field it cannot prove, not the fields this build
            # proved. The published row stood in for the whole record, so a venue this build read from its own
            # match page was thrown away because a different block (stats) could not be restated - and because the
            # published file never gained it, every later build threw it away again. A block this build proved
            # fills a gap the published row has, and never overwrites a value that row already carries.
            _proved_here = {_f: doc[_f] for _f in
                            ('venue', 'referee', 'round', 'coaches', 'form', 'h2h', 'stats', 'goals')
                            if doc.get(_f) and not _kept.get(_f)}
            _kept.update(_proved_here)
            # Owner 2026-12-08 (parent): a removal this build did not witness must say so. The stopped row used
            # to inherit the previous index row's absent map, so a venue the last build published and this one
            # cannot restate still read `probed_empty` - a claim that a page was read and carried nothing, which
            # this build cannot make about a value it never saw go. The field now says the removal was not
            # witnessed, and the row carries the drop it is stopped for instead of only naming the stop.
            _absent_eff = dict(prev_row.get('absent') or {})
            _absent_eff.update(doc.get('absent') or {})
            # a field this build has no value for, that a page was said to have read and not carried, is the
            # false claim: nothing here saw it go. It keeps its place in the map and changes what it says.
            _unwitnessed = sorted(f for f, st in _absent_eff.items()
                                  if st == 'probed_empty' and not _kept.get(str(f).split('.')[0])
                                  and not doc.get(str(f).split('.')[0]))
            for _f in _unwitnessed:
                _absent_eff[_f] = 'removed_unwitnessed'
            # Owner 2026-12-08 (parent): a stop holds back the field it cannot prove, not the fields this build
            # proved. The published row stood in for the whole record, so a venue this build read from its match
            # page was thrown away because a different block (stats) could not be restated - and because the
            # published file never gained it, every later build threw it away again. It is not published here
            # (that is a change to what the screen shows and it gets its own patch), but the row now says so
            # instead of calling it a value nobody witnessed leaving.
            _held_by_stop = {_f: 'held_by_stop' for _f in
                             ('venue', 'referee', 'round', 'coaches', 'form', 'h2h', 'stats', 'goals')
                             if doc.get(_f) and not _kept.get(_f)}
            _absent_eff.update(_held_by_stop)
            _kept['stopped'] = dict(doc.get('stopped') or {},
                                    reasons={f: stop_reason(f, _absent_eff, reads) for f in stopped})
            _kept['absent'] = _absent_eff
            # the stopped row says which of the three states each block is in, from the map it actually publishes
            _kept['coverage'] = field_coverage(_kept, _cov_sources, _cov_not_read)
            docs[mk] = _kept
            _row = row_file(stopped_row(prev_row, _kept['stopped'], _absent_eff, centre_facts, reads),
                            fn_rel, True)
            # the has map is read off what the row now serves, not off the previous file: the index said venue
            # false while the file carried the ground this build read
            _row['has'] = {_f: bool(_kept.get(_f)) for _f in
                           ('venue', 'referee', 'round', 'coaches', 'form', 'h2h', 'stats', 'goals')}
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
            continue
        docs[mk] = doc

    if stopped_rows:
        # Owner 2026-12-08 (parent): "0 published values changed" and "436 rows stopped" must never look the
        # same from outside, so the line carries its denominator.
        print('stopped %d of %d rows that lost a published field: %s'
              % (len(stopped_rows), len(index_rows), ', '.join(sorted(stopped_rows)[:5])))
    carried = carry_forward(prev_index, index_rows)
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
    if carried:
        print('carried forward %d entries this cycle did not rebuild' % len(carried))

    pub_summary = {}
    for comp, fields in publication.items():
        pub_summary[comp] = {}
        for f, c in fields.items():
            state = 'published' if c['pages_with'] else ('probed_empty' if c['pages_read'] else 'not_probed')
            pub_summary[comp][f] = {'fixtures': c['pages_read'], 'with_field': c['pages_with'], 'state': state}

    # Owner 2026-12-07 (gate): a match_key whose second field is not a time is unusable, because the app splits
    # the key on the pipe. Same rule as the centre and match_stats: hold the row out with its reason, keep it whole,
    # and let it walk back in when a kickoff is announced.
    held_details = {}
    for mk in list(index_rows):
        parts = str(mk).split('|')
        if len(parts) >= 2 and re.match(r'^\d{1,2}:\d{2}$', parts[1].strip()):
            continue
        held_details[mk] = index_rows.pop(mk)
    if held_details:
        print('held %d match(es) whose key carries no kickoff time: %s' % (len(held_details), ', '.join(held_details)))
    # Owner 2026-12-08 (parent): a fixture the centre carries and this index does not was a silence a consumer
    # could only notice by diffing two files, and even then it could not tell "nothing has been read for this
    # fixture" from "the build dropped it". It is declared here, keyed by its reason.
    not_indexed = not_indexed_block(rows, index_rows, held_details)

    # Owner 2026-12-08 (parent): this index is built against a centre that moves every three minutes, so every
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
    counts = {f: sum(1 for r in index_rows.values() if r['has'][f]) for f in
              ('venue', 'referee', 'round', 'coaches', 'form', 'h2h', 'stats', 'goals')}
    counts['city'] = sum(1 for r in index_rows.values() if r['has_city'])
    counts['probed'] = sum(1 for r in index_rows.values() if r['probed'])
    # The states are read from the row as it will be served, not from the doc that was built for it: a stopped
    # row publishes the previous file, and its absent map is the one the gate will see. Computing the states here
    # is what keeps the two from disagreeing.
    for _r in index_rows.values():
        # Owner 2026-12-08 (parent): one invariant for every row the index serves, rebuilt or carried forward.
        # `absent` says why a field is not shown, so a field the row shows cannot also be explained as missing
        # (the gate counted one value as present and missing at once on four rows), and a field the row shows is
        # not a drop (it counted the same value again in field_dropped). A nested path under a block that is
        # shown stays: venue.country_code can be missing while the venue itself is published.
        _abs = _r.get('absent')
        if isinstance(_abs, dict):
            for _f in [k for k in list(_abs) if '.' not in str(k) and (_r.get('has') or {}).get(k)]:
                _abs.pop(_f, None)
        _d = _r.get('dropped')
        if isinstance(_d, dict):
            _d['fields'] = [f for f in (_d.get('fields') or [])
                            if '.' in str(f) or not (_r.get('has') or {}).get(f)]
            if not _d['fields']:
                _r.pop('dropped', None)
        # Owner 2026-12-08 (parent): every row the index serves - rebuilt, carried forward from an earlier cycle,
        # or stopped - has to account for every field it stopped publishing, with a state that is not an unknown
        # one and a sentence saying why. A carried row kept the state it was written with and none of the prose, so
        # a correction made two cycles ago read as a loss today. This is the last place every row passes through,
        # so the invariant is enforced here rather than in each of the three paths that build a row.
        _abs = _r.get('absent') if isinstance(_r.get('absent'), dict) else {}
        _fields = (_r.get('dropped') or {}).get('fields') if isinstance(_r.get('dropped'), dict) else _r.get('dropped')
        if isinstance(_fields, str):
            _fields = [_fields]
        for _f in (_fields or []):
            _st = str(_abs.get(_f) or '').strip()
            if not _st or _st in UNKNOWN_STATES:
                _st = 'the previous build published this field and this cycle read no source that states it'
                _abs[_f] = _st
            if ' ' in _st and len(_st) > 40:
                continue  # the state is itself the sentence
            _why = DROP_STATE_REASONS.get(_st) or (
                'the previous build published this field and this build has no source that states it (%s)' % _st)
            _r.setdefault('absent_reason', {})[_f] = _why
        _r['coverage'] = {_f: field_state(bool((_r.get('has') or {}).get(_f)), (_r.get('absent') or {}).get(_f))
                          for _f in ('venue', 'referee', 'round', 'coaches', 'form', 'h2h', 'stats', 'goals')}
    # Owner 2026-12-08 (parent): the split the gate needs to keep `venue_missing` worth reading. present,
    # checked_absent and missing are three answers, and checked_absent says which source-grounded reason it is.
    cov_counts = {}
    for _f in ('venue', 'referee', 'round', 'coaches', 'form', 'h2h', 'stats', 'goals'):
        _c = {'present': 0, 'checked_absent': 0, 'missing': 0}
        for _r in index_rows.values():
            _st = ((_r.get('coverage') or {}).get(_f) or 'missing')
            _c[_st] = _c.get(_st, 0) + 1
        cov_counts[_f] = _c
    cov_reasons = {}
    cov_missing = {}
    for _f in ('venue', 'referee', 'stats'):
        _d, _m = {}, {}
        for _r in index_rows.values():
            _st = ((_r.get('coverage') or {}).get(_f) or 'missing')
            _why = str((_r.get('absent') or {}).get(_f) or 'no written reason')
            if _st == 'checked_absent':
                _d[_why] = _d.get(_why, 0) + 1
            elif _st == 'missing':
                _m[_why] = _m.get(_why, 0) + 1
        cov_reasons[_f] = _d
        cov_missing[_f] = _m
    index = {
        'schema': 'match-details-index/3',
        'block': 'match_details',
        **index_stamps(center.get('updated_at')),
        'source_stamps': {'match_center.json': center.get('updated_at'),
                          'ys_match_page.json': ys_read,
                          'fotmob_match_ids.json': (fotmob_map_doc or {}).get('generated_at')},
        'note': 'One file per match under match_details/. Every value carries its own source, source_url '
                'and read_at_utc in `provenance`. `absent` says why a field is missing: not_probed (no '
                'source page read for this fixture) or probed_empty (a page was read and did not carry it). '
                '`conflicts` holds both values with both sources; nothing is averaged or silently picked. '
                '`renderings` holds the same name spelled two ways where one side was built by rule. '
                'For a person (referee, coach) the Arabic is written only when a source states it: a '
                'rule-built spelling is kept out of name_ar and left as name_ar_generated, with '
                'name_ar_absent=not_published. A venue name may be rule-built and says so. The '
                'channel, commentator and satellite half belongs to the channel lane and is not here. '
                'not_published_yet says a source that owns the field was read for a fixture still to come and '
                'had not published it yet; a fixture nobody could read says not_probed, because "we did not '
                'look" is not "the source says nothing". `not_indexed` names every centre fixture this index '
                'does not carry, with the reason it is not here, so an unlisted fixture is a stated fact rather '
                'than a silence. '
                'source_publication is measured: fixtures probed vs fixtures where the field was found. '
                '`coverage` says, for every block on every row, which of three states it is in: present, '
                'checked_absent (a source was read and did not carry it, or no source can state it, and the '
                'sources read are named for venue and referee) or missing (nothing states why, so it is a '
                'defect). coverage_counts adds them up; only missing is a defect count.',
        'centre_age_min': _centre_age,
        'coverage_counts': cov_counts,
        'coverage_absent_reasons': cov_reasons,
        'coverage_missing_reasons': cov_missing,
        'counts': dict(counts, matches=len(index_rows), conflicts=conflicts_total,
                       renderings=sum(len(d.get('renderings') or []) for d in docs.values())),
        'source_publication': pub_summary,
        'matches': index_rows,
        'held': ({mk: {'reason': 'match_key carries no kickoff time (the source has not announced one)',
                       'detail': doc} for mk, doc in held_details.items()} if held_details else None),
        'not_indexed': not_indexed,
    }

    if write:
        out = os.path.join(ROOT, OUT_DIR)
        os.makedirs(out, exist_ok=True)
        for mk, doc in docs.items():
            with open(os.path.join(out, slug(mk) + '.json'), 'w', encoding='utf-8') as f:
                json.dump(doc, f, ensure_ascii=False, indent=1)
        with open(os.path.join(ROOT, INDEX), 'w', encoding='utf-8') as f:
            json.dump(index, f, ensure_ascii=False, indent=1)
        print('wrote %d match files + %s' % (len(docs), INDEX))
    print('centre: updated_at %s, %s min old when this index was built'
          % (_centre_stamp, _centre_age if _centre_age is not None else 'unknown'))
    if unread:
        print('not indexed: %d fixtures with nothing read yet (the index population is what has been read)' % unread)
    if resolved_now and write:
        fotmob_map_doc = fotmob_map_doc or {}
        fotmob_map_doc['ids'] = fotmob_map
        fotmob_map_doc['resolved_by_build'] = {
            'count': resolved_now, 'at_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
            'rule': 'written here only when scripts/resolve_fotmob_ids.one() proved the id against this fixture'}
        with open(os.path.join(ROOT, ID_MAP_FILE), 'w', encoding='utf-8') as f:
            json.dump(fotmob_map_doc, f, ensure_ascii=False, indent=1)
        print('id map: %d id(s) resolved and written to %s' % (resolved_now, ID_MAP_FILE))
    if id_unresolved:
        # Owner 2026-12-08 (parent): "17 unresolved" and "101 filled" are the same sentence from two directions,
        # and only one of them says what to do next. The count is printed with the resolver's own reasons.
        _by = {}
        for _mk, _st in id_unresolved.items():
            _by[_st] = _by.get(_st, 0) + 1
        print('id map: %d fixture(s) inside the window could not be resolved and stay unresolved with a reason %s'
              % (len(id_unresolved), json.dumps(_by, ensure_ascii=False)))
    for _f in ('venue', 'referee', 'stats'):
        _c = cov_counts.get(_f) or {}
        print('coverage %s: present %d, checked_absent %d, missing %d of %d -> %s_missing %d, '
              '%s_checked_absent %d'
              % (_f, _c.get('present', 0), _c.get('checked_absent', 0), _c.get('missing', 0),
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
    main()
