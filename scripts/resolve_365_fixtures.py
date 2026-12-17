#!/usr/bin/env python3
"""Give a fixture the 365scores game id its venue, referee, round and status can be read from.

Why this exists (owner 2026-12-07): 153 of the centre's 495 fixtures carry no FotMob match id, so the
details builder could not read them at all and skipped them without saying so. 365 states a venue
(Arabic name, country), the appointed official, the round and the status on one game payload, and it
has a page for those fixtures. What it needs is the game id, and nothing in this repo could find one
for a fixture that is not today's: the allscores endpoint answers with today's card whatever dates it
is given (measured 2026-12-07: startDate=2026-12-08 returned 136 games, every one of them on
2026-12-07).

So the id is found from the competition instead:
  1. The competition's 365 id comes from data/competition_canonical.json (42 of 54 competitions carry
     a c365_id proven against 365's own record), else from a name search that keeps sportId == 1.
  2. `/web/games/results/?competitions=<id>` gives the latest matchday and `paging` in both
     directions, so the walk goes forward into fixtures not yet played and back into the ones that
     were, up to four pages each way.
  3. A game is the fixture only when BOTH club names match after normalisation AND the kickoff is
     within 60 seconds. One candidate, or nothing.

The answer goes to data/fixture_365_ids.json as `game_365_id` with `via`, `evidence` and `read_at_utc`,
or a state (`not_found`, `ambiguous`, `no_competition`) with what was rejected. A fixture that cannot
be resolved keeps no id: a wrong game id is a wrong referee and a wrong stadium on the screen.

usage: resolve_365_fixtures.py [--write] [--only KEY] [--limit N] [--refresh] [--workers N]
                                [--include-fotmob-rows]
"""
import datetime as dt
import difflib
import hashlib
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import fixture_match  # noqa: E402 - the one comparison every lane uses
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ar_text as ar  # noqa: E402  the one Arabic fold
from net_url import quote_url  # a url that carries text is quoted before it reaches the network

ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.path.join(ROOT, '.resolve_cache')
OUT = 'data/fixture_365_ids.json'
UA = ('Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) '
      'Chrome/120.0 Safari/537.36')
Q = 'appTypeId=5&langId=27&timezoneName=Africa/Cairo&userCountryId=21'
BASE = 'https://webws.365scores.com'
SEARCH = BASE + '/web/search/?' + Q + '&query=%s'
RESULTS = BASE + '/web/games/results/?' + Q + '&competitions=%s&sportTypeId=1'
# The results walk never carries a game that has not been played: measured 2026-12-07 on the U17 World Cup,
# where the quarter-final (game 4905517) sits on the fixtures card and is absent from 65 results rows. The
# fixtures card is the one that answers for tonight, so both are read and merged.
FIXTURES = BASE + '/web/games/fixtures/?' + Q + '&competitions=%s&sportTypeId=1'
NAME_FLOOR = 0.85        # a club name has to be this close to be the same club
COMP_FLOOR = 0.75        # a competition name is only a hint: the fixture match below is the proof
KICKOFF_SLACK = 60
PAGES_EACH_WAY = 8
# an unresolved verdict used to be carried forward forever, so a fixture the
# source could not place on one night stayed blind. A resolved id stands; anything else is re-attempted
# once its verdict is older than this.
VERDICT_TTL_H = 6


def norm(s):
    s = ar.fold(s, form='NFKD', marks=ar.MARKS + '\u0670', letters=ar.LETTERS_WIDE, keep='all')
    # measured 2026-12-10 on the 494 resolved fixtures: zero pairs differ by a leading ال, so this
    # strip changes nothing today. It stays because club names are not person names: on clubs the
    # ال is the article. Do not remove it to "unify" with the player-name rule - that rule had to
    # drop its own strip for the opposite reason.
    s = re.sub(r'(?<![\w\u0600-\u06ff])ال', '', s)
    s = re.sub(r'(?i)(?<!\w)(fc|sc|cf|ac|club)(?!\w)', ' ', s)
    s = re.sub(r'(?i)(تحت|u)\s*-?\s*(1[5-9]|2[0-3])(?![0-9])', ' ', s)
    s = re.sub(r'[^\w\u0600-\u06ff ]', ' ', s)
    return re.sub(r'\s+', ' ', s).strip().lower()


def sim(a, b):
    return difflib.SequenceMatcher(None, norm(a), norm(b)).ratio()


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
    """The share of the shorter name's words the other name carries, either way round."""
    ta, tb = name_tokens(a), name_tokens(b)
    if not ta or not tb:
        return 0.0
    short, long_ = (ta, tb) if len(ta) <= len(tb) else (tb, ta)
    hit = sum(1 for t in short
              if any(t in x or x in t or difflib.SequenceMatcher(None, t, x).ratio() >= 0.75 for x in long_))
    return hit / float(len(short))


def team_name_sim(a, b):
    """A club-name score that reads the words, not only the characters.

    `sim()` compares characters: «كيرات» against «كايرات ألماتي» scores 0.53 and «هارتس» against «هارت اوف
    ميدلوثيان» 0.35, both under NAME_FLOOR, so the fixture stays unresolved while the game sits in the listing.
    The words are what agree, so a club name is scored on its words and the character ratio is the floor.

    Owner 2026-12-11 (parent): this file carried its own copy of that score, and the copy could not see the
    documented alias table - so قرطاجنة against كارتاخينا scored 0.38 here while `fixture_match.team_sim` had the
    pair at 1.0, and the same club was the same club in every lane but this one. Measured on the five fixtures
    left unresolved inside the backfill window: every one of them sat in 365's day listing at the fixture's own
    kickoff, and the name was the only thing that failed. The comparison now lives in one place.
    """
    return fixture_match.team_sim(a, b)


def competition_fields(rec, g):
    """The competition agreement recorded beside a decision, and whether it could be compared at all.

    `comp: 0.0` means "no agreement" only when both names were there to compare. When one side carries no name
    the number is zero because there was nothing to compare, so `comp_unknown` says which zero it is - a reader
    must not turn a missing name into a judgement a month later.
    """
    ours = rec.get('competition_ar') or ''
    theirs = g.get('competitionDisplayName') or ''
    if not ours or not theirs:
        return {'comp': 0.0, 'comp_unknown': True}
    return {'comp': round(sim(ours, theirs), 3), 'comp_unknown': False}


def to_utc(s):
    if not s:
        return None
    try:
        return dt.datetime.fromisoformat(s.replace('Z', '+00:00')).astimezone(dt.timezone.utc)
    except (TypeError, ValueError):
        return None


def get(url, refresh=False):
    os.makedirs(CACHE, exist_ok=True)
    p = os.path.join(CACHE, hashlib.sha1(url.encode('utf-8')).hexdigest() + '.json')
    if os.path.exists(p) and not refresh:
        with open(p, encoding='utf-8') as f:
            return json.load(f)
    req = urllib.request.Request(quote_url(url), headers={'User-Agent': UA})
    with urllib.request.urlopen(req, timeout=40) as r:
        body = json.loads(r.read().decode('utf-8', 'replace'))
    with open(p, 'w', encoding='utf-8') as f:
        json.dump(body, f)
    return body


def competition_id(name, refresh=False):
    """The 365 competition id for a feed competition name, from the canonical table or a search."""
    canon = os.path.join(ROOT, 'data/competition_canonical.json')
    try:
        with open(canon, encoding='utf-8') as f:
            rows = json.load(f).get('competitions') or []
    except (OSError, ValueError):
        rows = []
    for row in rows:
        if not row.get('c365_id'):
            continue
        names = [row.get('name_ar')] + list(row.get('aliases') or [])
        if name in names:
            return str(row['c365_id']), 'competition_canonical.json', None
    query = re.sub(r'\s*\|\s*', ' ', name or '').strip()
    if not query:
        return None, None, 'no_competition_name'
    try:
        doc = get(SEARCH % urllib.parse.quote(query), refresh)
    except (urllib.error.HTTPError, urllib.error.URLError, OSError, ValueError) as e:
        return None, None, 'search_failed: %s' % getattr(e, 'code', type(e).__name__)
    cands = []
    for c in doc.get('competitions') or []:
        if c.get('sportId') != 1:
            continue
        s = sim(query, c.get('name') or '')
        if s >= COMP_FLOOR:
            cands.append({'id': c.get('id'), 'name': c.get('name'), 'sim': round(s, 3)})
    cands.sort(key=lambda c: -c['sim'])
    if not cands:
        return None, None, 'no_competition_named'
    if len(cands) > 1 and abs(cands[0]['sim'] - cands[1]['sim']) < 0.02:
        return None, None, 'ambiguous_competition'
    return str(cands[0]['id']), 'competition search', cands[:3]


def competition_games(cid, refresh=False):
    """Every game 365 lists for the competition, walking forward and back from the latest matchday."""
    games, seen, errors = [], set(), None
    try:
        doc = get(FIXTURES % cid, refresh)
        for g in doc.get('games') or []:
            if g.get('id') not in seen:
                seen.add(g.get('id'))
                games.append(g)
    except (urllib.error.HTTPError, urllib.error.URLError, OSError, ValueError) as e:
        errors = 'fixtures_failed: %s' % getattr(e, 'code', type(e).__name__)
    url = RESULTS % cid
    try:
        doc = get(url, refresh)
    except (urllib.error.HTTPError, urllib.error.URLError, OSError, ValueError) as e:
        return games, errors or ('results_failed: %s' % getattr(e, 'code', type(e).__name__))
    for g in doc.get('games') or []:
        if g.get('id') not in seen:
            seen.add(g.get('id'))
            games.append(g)
    paging = doc.get('paging') or {}
    for direction in ('nextPage', 'previousPage'):
        nxt = paging.get(direction)
        for _ in range(PAGES_EACH_WAY):
            if not nxt:
                break
            try:
                doc = get(BASE + nxt, refresh)
            except (urllib.error.HTTPError, urllib.error.URLError, OSError, ValueError) as e:
                errors = 'page_failed: %s' % getattr(e, 'code', type(e).__name__)
                break
            for g in doc.get('games') or []:
                if g.get('id') not in seen:
                    seen.add(g.get('id'))
                    games.append(g)
            paging = doc.get('paging') or {}
            nxt = paging.get(direction)
    return games, errors


# Owner 2026-12-17 22:30 EET (parent): this command had no ceiling of its own. The details lane's runs #668, #669,
# #670 and #672 sat 25, 23, 36 and 20 minutes on it and every step marker stayed at 18:27:49Z - nothing was being
# written - so the only thing that ever ended the walk was the job's own timeout, and a killed run publishes nothing.
# A budget stops the walk, keeps every verdict it finished, and says how many fixtures it did not reach; their
# previous verdicts stand, because a fixture nobody re-read is not a fixture that changed.
BUDGET = {'deadline': None, 'attempted': set(), 'skipped': set()}


def budget_spent():
    return BUDGET['deadline'] is not None and time.time() >= BUDGET['deadline']


def _attempt(rec):
    """Count one fixture as reached, or as skipped when the budget is gone."""
    if budget_spent():
        BUDGET['skipped'].add(rec['match_key'])
        return False
    BUDGET['attempted'].add(rec['match_key'])
    return True


def resolve_all(rows, refresh=False, workers=6):
    by_comp = {}
    for r in rows:
        by_comp.setdefault(r.get('competition_ar') or '', []).append(r)

    comp_ids = {}
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for name, (cid, via, err) in zip(by_comp, ex.map(
                lambda n: competition_id(n, refresh), list(by_comp))):
            comp_ids[name] = (cid, via, err)

    games_by_comp = {}
    with ThreadPoolExecutor(max_workers=workers) as ex:
        todo = [(name, cid) for name, (cid, via, err) in comp_ids.items() if cid]
        for (name, cid), (games, err) in zip(todo, ex.map(
                lambda t: competition_games(t[1], refresh), todo)):
            games_by_comp[name] = (games, err)

    out = {}
    for name, fixtures in by_comp.items():
        cid, via, cerr = comp_ids[name]
        games, gerr = games_by_comp.get(name, ([], None))
        for rec in fixtures:
            if not _attempt(rec):
                continue
            out[rec['match_key']] = match_one(rec, cid, via, cerr, games, gerr)

    # Second pass: a fixture whose competition could not be named, or whose competition page did not
    # carry it, gets one more try from the home club's own page. The proof is the same one - both club
    # names and the kickoff - so a loose competition name cannot let a wrong game through here either.
    retry = [r for r in rows if out.get(r['match_key'], {}).get('state') != 'resolved']
    if retry and budget_spent():
        BUDGET['skipped'].update(r['match_key'] for r in retry)
        retry = []
    if retry:
        with ThreadPoolExecutor(max_workers=workers) as ex:
            fetched = list(ex.map(lambda r: club_games_for(r, refresh), retry))
        for rec, (games, err, cands, tries) in zip(retry, fetched):
            mk = rec['match_key']
            first = out.get(mk) or {}
            first['club_route_sides'] = [{k: v for k, v in t.items() if k != 'candidates'} for t in tries]
            if not games:
                first['club_route'] = err or 'no_club_games'
                out[mk] = first
                continue
            second = match_one(rec, None, None, None, games, err)
            if second.get('state') == 'resolved':
                second['via'] = 'club page forward and backward walk'
                second['evidence']['club_candidates'] = cands
                second['club_route_sides'] = first['club_route_sides']
                out[mk] = second
            else:
                first['club_route'] = second.get('state')
                if second.get('candidates'):
                    first['club_route_candidates'] = second['candidates'][:3]
                out[mk] = first

    # Third pass: a fixture the club search could not name at all gets the day's own listing before it is
    # written `not_found`. The proof is the one every route uses - both names and the kickoff - and a game
    # whose time is not the fixture's is never accepted here. The competition is recorded beside the decision.
    third_pass = [r for r in rows if needs_day_listing(out.get(r['match_key']))]
    if third_pass and budget_spent():
        BUDGET['skipped'].update(r['match_key'] for r in third_pass)
        third_pass = []
    if third_pass:
        by_day = {}
        for r in third_pass:
            d = cairo_day(r)
            if d:
                by_day.setdefault(d, []).append(r)
        listings = {}
        with ThreadPoolExecutor(max_workers=workers) as ex:
            for d, got in zip(by_day, ex.map(lambda x: day_games(x, refresh), list(by_day))):
                listings[d] = got
        for d, recs in by_day.items():
            games, derr = listings.get(d, ([], None))
            for rec in recs:
                mk = rec['match_key']
                found = match_one(rec, None, None, None, games, derr, names_read_words=True)
                prev = out.get(mk) or {}
                if found.get('state') == 'resolved':
                    found['resolved_by'] = 'day_listing'
                    found['via'] = 'the day listing at the fixture kickoff'
                    found['listing_games'] = len(games)
                    found['club_route'] = 'no_club_named'
                    if prev.get('club_route_sides'):
                        found['club_route_sides'] = prev['club_route_sides']
                    out[mk] = found
                else:
                    prev['listing_games'] = len(games)
                    prev['listing_note'] = found.get('note') or found.get('state')
                    if found.get('candidates'):
                        prev['listing_candidates'] = found['candidates'][:3]
                    out[mk] = prev
    return out


CLUB_SEARCH = SEARCH
CLUB_GAMES = BASE + '/web/games/results/?' + Q + '&competitors=%s&sportTypeId=1'
# The club route read only the results card, and the results card never carries a game that has not been played -
# the same fact this file's header already records for the competition route. A club's upcoming fixture was
# therefore invisible on the fallback route: 12 of the 24 `no_competition_named` fixtures are that shape.
CLUB_FIXTURES = BASE + '/web/games/fixtures/?' + Q + '&competitors=%s&sportTypeId=1'

# The club search answers with nothing for a short transliteration: «كيرات» for «كايرات ألماتي», «هارتس» for
# «هارت اوف ميدلوثيان». The fixture was then written `not_found` while the game sat in the day's own listing,
# one request away. The listing is read per Cairo day, the way the scores lane already reads it.
ALLSCORES = BASE + '/web/games/allscores/?' + Q + '&sports=1&startDate=%s&endDate=%s'


def day_games(day, refresh=False):
    """Every game 365 lists for one Cairo date. ([], reason) when the listing could not be read."""
    y, m, d = (day or '').split('-')
    ds = '%s/%s/%s' % (d, m, y)
    try:
        doc = get(ALLSCORES % (ds, ds), refresh)
    except (urllib.error.HTTPError, urllib.error.URLError, OSError, ValueError) as e:
        return [], 'day listing unreadable: %s' % getattr(e, 'code', type(e).__name__)
    return doc.get('games') or [], None


def cairo_day(rec):
    """The Cairo date a fixture's kickoff falls on - the listing is read by that day, not by the UTC one."""
    kick, _ = kickoff_of(rec)
    if not kick:
        return None
    return (kick + dt.timedelta(hours=2)).strftime('%Y-%m-%d')


def needs_day_listing(prev):
    """Still unresolved, and no earlier route produced the game.

    Owner 2026-12-09 (parent): the listing was read only when the club search named no club at all, so a
    fixture whose clubs were named but whose game sat on neither club card (4 of the 5 fixtures at
    2026-12-09 11:00, Iraqi First Division) never reached the one route that reads the day itself. A
    competition with no 365 id (data/competition_canonical.json keeps الدوري العراقي الدرجة الأولى as a
    name-only entry) also stops before its page is walked, so that shape is admitted here too.
    """
    # 2026-12-11 (parent): `ambiguous_club` was the one club verdict that never reached the listing, and it is the
    # verdict that needs it most. Measured on the 10 unresolved fixtures inside the backfill window: 2 of them
    # (the English Championship pair at 2026-12-05 12:30 and 2026-12-06 12:00) came back `ambiguous_club` on one
    # side and `no_club_named` on the other, so the third pass never ran - while the game sat in the day listing
    # the whole time (read 2026-12-11: 365 lists ميدلزبره vs دربي كاونتي at 2026-12-05T14:30:00+02:00, the same
    # 12:30Z the centre carries). A club name that names two clubs is not a reason to stop; the listing matches
    # the pair, not the single club, so it is a stricter test than the one that failed.
    prev = prev or {}
    if prev.get('state') == 'resolved':
        return False
    return (prev.get('club_route') in ('no_club_named', 'not_found', 'ambiguous_club')
            or prev.get('state') == 'no_competition_named')


def verdict_age_h(entry):
    """Hours since a stored verdict was read, or None when the entry carries no readable time."""
    stamp = (entry or {}).get('read_at_utc') or ''
    try:
        then = dt.datetime.strptime(stamp, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=dt.timezone.utc)
    except (TypeError, ValueError):
        return None
    return (dt.datetime.now(dt.timezone.utc) - then).total_seconds() / 3600.0


def verdict_still_stands(entry):
    """A resolved id stands for good; an unresolved verdict only stands while it is younger than the TTL."""
    entry = entry or {}
    if not entry:
        return False
    if entry.get('state') == 'resolved':
        return True
    age = verdict_age_h(entry)
    return age is not None and age < VERDICT_TTL_H


def club_games(name, refresh=False):
    """The club's own 365 page, walked both ways: the fallback when the competition is not findable.

    A club name is only a locator here too: the fixture still has to match on both names and the
    kickoff, and a name that is close to two clubs is rejected rather than picked.
    """
    if not name:
        return None, 'empty_club_name', []
    try:
        doc = get(CLUB_SEARCH % urllib.parse.quote(name), refresh)
    except (urllib.error.HTTPError, urllib.error.URLError, OSError, ValueError) as e:
        return None, 'club_search_failed: %s' % getattr(e, 'code', type(e).__name__), []
    cands = []
    for c in doc.get('competitors') or []:
        if c.get('sportId') != 1:
            continue
        sc = sim(name, c.get('name') or '')
        if sc >= NAME_FLOOR:
            cands.append({'id': c.get('id'), 'name': c.get('name'), 'sim': round(sc, 3)})
    cands.sort(key=lambda c: -c['sim'])
    if not cands:
        return None, 'no_club_named', []
    if len(cands) > 1 and abs(cands[0]['sim'] - cands[1]['sim']) < 0.02:
        return None, 'ambiguous_club', cands[:4]
    cid = cands[0]['id']
    games, seen, card_errors = [], set(), []
    for url in (CLUB_FIXTURES, CLUB_GAMES):
        try:
            doc = get(url % cid, refresh)
        except (urllib.error.HTTPError, urllib.error.URLError, OSError, ValueError) as e:
            card_errors.append('%s: %s' % ('fixtures' if url is CLUB_FIXTURES else 'results',
                                           getattr(e, 'code', type(e).__name__)))
            continue
        for g in doc.get('games') or []:
            if g.get('id') not in seen:
                seen.add(g.get('id'))
                games.append(g)
    if not games:
        return None, 'club_games_failed: %s' % (', '.join(card_errors) or 'both cards empty'), cands[:2]
    paging = doc.get('paging') or {}
    for direction in ('nextPage', 'previousPage'):
        nxt = paging.get(direction)
        for _ in range(PAGES_EACH_WAY):
            if not nxt:
                break
            try:
                doc = get(BASE + nxt, refresh)
            except (urllib.error.HTTPError, urllib.error.URLError, OSError, ValueError):
                break
            for g in doc.get('games') or []:
                if g.get('id') not in seen:
                    seen.add(g.get('id'))
                    games.append(g)
            paging = doc.get('paging') or {}
            nxt = paging.get(direction)
    return games, None, cands[:2]


def club_games_for(rec, refresh=False):
    """The fixture's club pages, home then away.

    A club name is only a locator here - the fixture still has to match on both names and the kickoff - but a
    home name that matches no 365 club was ending the route, and 10 of the 24 `no_competition_named` fixtures
    were that shape: the away club's page was never asked. Where neither side can be named, that is the finding.
    """
    tries = []
    for side in ('home_ar', 'away_ar'):
        name = rec.get(side)
        if not name:
            continue
        games, err, cands = club_games(name, refresh)
        tries.append({'side': side, 'name': name, 'error': err,
                      'games': len(games or []), 'candidates': (cands or [])[:2]})
        if games:
            return games, None, cands, tries
    first = tries[0] if tries else {'error': 'empty_club_name', 'candidates': []}
    return None, first.get('error') or 'no_club_games', first.get('candidates') or [], tries


def kickoff_of(rec):
    """(utc, where it came from). A row with no kickoff_utc still states its kickoff in the match_key.

    The key's `date|HH:MM` is UTC, not local: on all 480 centre rows that carry a kickoff_utc, the key's two
    fields equal its first sixteen characters. So a row whose kickoff_utc is missing is not a row without a
    kickoff, and `no_kickoff` was the wrong answer for it.
    """
    k = to_utc(rec.get('kickoff_utc') or '')
    if k:
        return k, 'kickoff_utc'
    parts = (rec.get('match_key') or '').split('|')
    if len(parts) >= 2 and re.match(r'^\d{4}-\d{2}-\d{2}$', parts[0]) and re.match(r'^\d{2}:\d{2}$', parts[1]):
        k = to_utc('%sT%s:00Z' % (parts[0], parts[1]))
        if k:
            return k, 'match_key (date|HH:MM in the key is UTC, as kickoff_utc is on every row that carries one)'
    return None, None


CROSSWALK = 'ys_365_crosswalk.json'
_CW = {}


def crosswalk_map():
    """ys team id -> the 365 competitor id the crosswalk proved, and nothing for an id it proved two of.

    Owner 2026-12-08 (parent 16:41): a club's Arabic spelling is not an identity, and the name gate refused games
    the competition page was already carrying ("سيلتا فيغو" against 365's "سيلتا فيجو"). The crosswalk is the
    identity: ys team id -> 365 competitor id, built from pairs whose names matched exactly one competitor at a
    kickoff within a minute and never conflicted. An id the crosswalk maps to two competitors proves neither, so
    it maps to nothing and the fixture stays unresolved instead of being guessed.
    """
    if _CW:
        return _CW
    pairs = []
    try:
        with open(os.path.join(ROOT, CROSSWALK), encoding='utf-8') as f:
            pairs = (json.load(f) or {}).get('pairs') or []
    except (OSError, ValueError):
        pairs = []
    for p in pairs:
        if not isinstance(p, dict):
            continue
        ys = str(p.get('ys_id') or '')
        c365 = str(p.get('c365') or '')
        if not ys or not c365.isdigit():
            continue
        if ys in _CW and _CW[ys] != c365:
            _CW[ys] = None
            continue
        _CW.setdefault(ys, c365)
    return _CW


def crosswalk_competitors(rec):
    """The two 365 competitor ids this fixture's own team ids map to, or (None, None)."""
    cw = crosswalk_map()
    home, away = rec.get('home_team_id'), rec.get('away_team_id')
    if not home or not away:
        return None, None
    return cw.get('ys:%s' % home), cw.get('ys:%s' % away)


_COMP_INDEX = fixture_match.competition_index()


def match_one(rec, cid, via, cerr, games, gerr, names_read_words=False):
    mk = rec['match_key']
    out = {'match_key': mk, 'read_at_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}
    if not cid and not games:
        out.update({'state': cerr or 'no_competition'})
        return out
    kick, kick_from = kickoff_of(rec)
    if not kick:
        out.update({'state': 'no_kickoff'})
        if cid:
            out['competition_365_id'] = cid
        return out
    if kick_from != 'kickoff_utc':
        out['kickoff_from'] = kick_from
    # The club-name comparison is the character ratio on every route that already existed, byte for byte.
    # The day-listing route asks for the word-aware one, because a short transliteration («كيرات») can only
    # clear the floor on its words; widening the other routes is not part of that fix.
    name_score = team_name_sim if names_read_words else sim
    cw_home, cw_away = crosswalk_competitors(rec)
    if cw_home and cw_away:
        hits = []
        for g in games:
            gs = to_utc(g.get('startTime') or '')
            if not gs or abs((gs - kick).total_seconds()) > KICKOFF_SLACK:
                continue
            gh = str((g.get('homeCompetitor') or {}).get('id') or '')
            ga = str((g.get('awayCompetitor') or {}).get('id') or '')
            if gh == cw_home and ga == cw_away:
                hits.append((g, int(abs((gs - kick).total_seconds()))))
        if len(hits) == 1:
            g, delta = hits[0]
            out.update({'state': 'resolved', 'game_365_id': g.get('id'),
                        'via': 'crosswalk (ys team id -> 365 competitor id) at the fixture kickoff',
                        'identity': 'crosswalk',
                        'identity_ids': {'ys_home': rec.get('home_team_id'),
                                         'ys_away': rec.get('away_team_id'),
                                         'competitor_365_home': cw_home,
                                         'competitor_365_away': cw_away},
                        'resolved_by': 'crosswalk_pair', 'score': 1.0,
                        **competition_fields(rec, g),
                        'evidence': {'home_365': (g.get('homeCompetitor') or {}).get('name'),
                                     'away_365': (g.get('awayCompetitor') or {}).get('name'),
                                     'kickoff_delta_s': delta}})
            if cid:
                out['competition_365_id'] = cid
            return out
        if len(hits) > 1:
            out.update({'state': 'ambiguous', 'identity': 'crosswalk',
                        'candidates': [{'game_365_id': g.get('id'), 'kickoff_delta_s': d} for g, d in hits[:4]]})
            if cid:
                out['competition_365_id'] = cid
            return out
    # The names and the competition are decided in one place (scripts/fixture_match.py): the tight window, one
    # strong game in the wide window, one strong game on the same Cairo day, one recognised side at the same start
    # minute, and the competition decided by the registry. This lane scored names on its own - a character ratio,
    # its own floor, its own one-side rule - and the same fixture read differently here than in the other lanes
    #. Measured before the removal on 2026-12-08: this lane and the shared matcher agreed on all
    # 27 games both resolved, and its four extra resolutions were three fixtures the screen hides and one
    # the shared matcher now finds by rule.
    g, decision = fixture_match.pick(rec, games, _COMP_INDEX)
    if g:
        home, away = fixture_match.names_of(g)
        how = decision.get('resolved_by') or decision.get('matched_by')
        out.update({'state': 'resolved', 'game_365_id': g.get('id'),
                    'via': '%s + the shared comparison' % (via or 'competition search'),
                    'resolved_by': decision.get('matched_by'), 'how': how,
                    'score': decision.get('score'), 'comp': decision.get('comp'),
                    'comp_unknown': decision.get('comp_unknown', False),
                    'kickoff_delta_s': int(round((decision.get('kickoff_delta_minutes') or 0) * 60)),
                    'evidence': {'home_365': home, 'away_365': away,
                                 'matched_side': decision.get('matched_side'),
                                 'extra_words': decision.get('extra_words'),
                                 'resolved_by': how},
                    'identity': ('one side named at the fixture kickoff, with the competition agreeing - a club '
                                 'cannot play two matches at the same instant'
                                 if decision.get('matched_by') == 'one_side_at_kickoff'
                                 else 'the names and the competition at the kickoff (%s)' % how),
                    **competition_fields(rec, g)})
        for key in ('competition_label_resolved', 'competition_agrees_by_spelling', 'competition_unverified'):
            if key in decision:
                out[key] = decision[key]
        if cid:
            out['competition_365_id'] = cid
        return out
    state = decision.get('state')
    if state == fixture_match.TIE_UNRESOLVED:
        out.update({'state': 'ambiguous', 'candidates': decision.get('tie') or [],
                    'note': decision.get('reason')})
    elif state == 'competition_refused':
        out.update({'state': 'competition_refused', 'note': decision.get('reason')})
    else:
        out.update({'state': 'not_found', 'note': gerr or decision.get('reason')
                    or 'no game matched both club names and the kickoff'})
    if cid:
        out['competition_365_id'] = cid
    return out




# 2026-12-11 (parent): 354 finished fixtures carry a FotMob match id and were therefore never a target here - the
# details build was meant to read them from FotMob, and FotMob is not a permitted source, so nothing filled them and
# nothing said so. The flag below opens that exclusion for one bounded pass over the days below and nothing else;
# off by default, so the scheduled run behaves exactly as it did before and no window widens on its own.
INCLUDE_FOTMOB_FLAG = '--include-fotmob-rows'
FOTMOB_BACKFILL_WINDOW = ('2026-11-29', '2026-12-10')


def in_backfill_window(row):
    """Whether this fixture's own Cairo day is inside the one pass the flag is allowed to open."""
    day = str((row or {}).get('match_key') or '')[:10]
    return FOTMOB_BACKFILL_WINDOW[0] <= day <= FOTMOB_BACKFILL_WINDOW[1]


def targets(include_fotmob=False):
    with open(os.path.join(ROOT, 'match_center.json'), encoding='utf-8') as f:
        centre = json.load(f)['matches']
    with open(os.path.join(ROOT, 'match_stats.json'), encoding='utf-8') as f:
        st = json.load(f)
    team_ids = set()
    for m in centre:
        for side in ('home_team_id', 'away_team_id'):
            v = m.get(side)
            if v not in (None, ''):
                team_ids.add(str(v))
    with_fm = set()
    for m in st.get('matches') or []:
        fid = m.get('fotmob_match_id')
        if not fid:
            continue
        # match_stats.json writes a team id into fotmob_match_id for 68 of its 443
        # rows (measured on 9f3b5e58: the 5 fixtures at 2026-12-09 11:00 among them). A match id equal to one
        # of the two team ids is not a match id, and treating it as one hid those fixtures from every run.
        if str(fid) in team_ids:
            continue
        for kk in (m.get('match_key'), m.get('rekeyed_from')):
            if kk:
                with_fm.add(str(kk))
    for a, b in (st.get('key_map') or {}).items():
        if a in with_fm:
            with_fm.add(str(b))
        if b in with_fm:
            with_fm.add(str(a))
    if include_fotmob:
        return [r for r in centre
                if any(k in with_fm for k in [r['match_key']] + list(r.get('legacy_keys') or []))
                and in_backfill_window(r)]
    return [r for r in centre
            if not any(k in with_fm for k in [r['match_key']] + list(r.get('legacy_keys') or []))]


def main():
    write = '--write' in sys.argv
    refresh = '--refresh' in sys.argv
    only = None
    limit = None
    workers = 6
    for i, a in enumerate(sys.argv):
        if a == '--only' and i + 1 < len(sys.argv):
            only = sys.argv[i + 1]
        if a == '--limit' and i + 1 < len(sys.argv):
            limit = int(sys.argv[i + 1])
        if a == '--workers' and i + 1 < len(sys.argv):
            workers = int(sys.argv[i + 1])
        if a == '--seconds' and i + 1 < len(sys.argv):
            seconds = int(sys.argv[i + 1])
            BUDGET['deadline'] = time.time() + seconds

    prev = {}
    try:
        with open(os.path.join(ROOT, OUT), encoding='utf-8') as f:
            prev = json.load(f).get('fixtures') or {}
    except (OSError, ValueError):
        pass

    rows = targets('--include-fotmob-rows' in sys.argv)
    if only:
        rows = [r for r in rows if r['match_key'] == only]
    # 389 followed fixtures had no address at all while the resolver's reads went
    # to whatever came first in the centre. A followed fixture is one the user is shown, so it is resolved first,
    # soonest kickoff first, and a fixture nobody follows is never spent on while a followed one is waiting.
    if '--followed-only' in sys.argv:
        rows = [r for r in rows if r.get('followed')]
    if '--skip-attempted' in sys.argv:
        # this used to skip every key already in the file, so yesterday's
        # `not_found` was a permanent verdict. It now skips only a verdict that still stands.
        rows = [r for r in rows if not verdict_still_stands(prev.get(r['match_key']))]
    if '--skip-resolved' in sys.argv:
        rows = [r for r in rows if (prev.get(r['match_key']) or {}).get('state') != 'resolved']
    if '--followed-first' in sys.argv:
        rows.sort(key=lambda r: (0 if r.get('followed') else 1, r.get('kickoff_utc') or ''))
    if limit:
        rows = rows[:limit]

    # The gate counters are published with the run: a zero here says the gate was never asked, not that it agreed
    #.
    fixture_match.reset_gate_stats()
    fresh = resolve_all(rows, refresh, workers)
    out = dict(prev)
    for mk, res in fresh.items():
        if prev.get(mk, {}).get('state') == 'resolved' and res.get('state') != 'resolved':
            continue  # a resolved id is never lost to a bad night on the source
        out[mk] = res

    states = {}
    for v in out.values():
        states[v.get('state')] = states.get(v.get('state'), 0) + 1
    counts = {'fixtures': len(out),
              'resolved': states.get('resolved', 0),
              'unresolved': len(out) - states.get('resolved', 0),
              'competition_gate': fixture_match.gate_stats()}
    doc = {'schema': 'fixture-365-ids/1',
           'generated_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
           'note': ('The 365 game id for every centre fixture that has no FotMob match id, or the state that '
                    'says why there is none. Found from the competition: the competition id comes from '
                    'data/competition_canonical.json or a name search, the competition page is walked up to '
                    '%d matchdays each way, and a game is accepted only when both club names match after '
                    'normalisation and the kickoff is within %d seconds. `evidence` records the names and the '
                    'delta the match was made on; a fixture with no single candidate keeps no id.'
                    % (PAGES_EACH_WAY, KICKOFF_SLACK)),
           'counts': counts, 'states': states, 'fixtures': out}
    print(json.dumps({'counts': counts, 'states': states}, sort_keys=True))
    if BUDGET['deadline'] is not None and BUDGET['skipped']:
        _reached = BUDGET['attempted']
        _resolved = sum(1 for _mk in _reached if (fresh.get(_mk) or {}).get('state') == 'resolved')
        print('stopped at the budget: %d of %d fixtures resolved (%d not reached this run; their previous verdicts '
              'stand and the file is still written)' % (_resolved, len(_reached), len(BUDGET['skipped'])))
    if write:
        p = os.path.join(ROOT, OUT)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'w', encoding='utf-8') as f:
            json.dump(doc, f, ensure_ascii=False, indent=1, sort_keys=True)
            f.write('\n')
        print('wrote %s (%d bytes)' % (OUT, os.path.getsize(p)))
    else:
        for k, v in list(fresh.items())[:8]:
            print(k, json.dumps(v, ensure_ascii=False)[:260])
    return 0


if __name__ == '__main__':
    sys.exit(main())
