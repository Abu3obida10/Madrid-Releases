#!/usr/bin/env python3
"""Build match_team_numbers.json: the two teams' season row and their last five meetings, per fixture.

What this file is for: the details screen's "numbers" half - each team's row in its competition's
table (position, played, won, drawn, lost, goals for, goals against, points) and the last five
meetings between the two sides.

Rules this builder keeps, because a wrong number on this screen is worse than a missing one:

* The key is the canonical match_key the app computes: date|time|ys:TEAM|ys:TEAM. No ys match id,
  no slug. A row that cannot be given that key is not written.
* Every number carries the competition and the season it belongs to. The season name is read from
  the 365 standings response itself (competitions[].seasons[]), never inferred from the date.
* Both sides or neither. A block is written only when BOTH teams resolve inside ONE table of the
  fixture's competition. Otherwise the match carries the reason it has no block:
  no_table / one_side_missing / ambiguous. The reason is for diagnosis, not for the screen.
* Identity first, names second. A team is resolved through ys_365_crosswalk.json (ys team id ->
  365 competitor id) against the table row's source_competitor_id. Only when that fails is a name
  tried: exact, then the curated alias table, then a unique high-similarity match. Two candidates
  is ambiguous, and ambiguous is not a match.
* Nothing is derived. goal difference is not in the table and is not computed here.
* A head-to-head row is written only when it has a date, a competition and a score. Rows the source
  carries without an Arabic competition name are dropped and counted, never printed as "Cup".
* The head-to-head source (FotMob's h2h block) carries no venue. No venue is written.

Sources read here: match_center.json (the fixtures), competition_standings.json (the tables),
ys_365_crosswalk.json (team identity), data/club_name_aliases.json (spellings), match_h2h.json
(the meetings), and webws.365scores.com/web/standings/ once per competition for the season name.

Usage: build_match_team_numbers.py [--write] [--no-fetch] [--limit N] [--only-match KEY]
"""
import difflib
import json
import os
import re
import sys
import time
import urllib.request

import name_corrections  # the Arabic name table, one owner for every lane that prints a name
import team_names  # one name per team id, decided once
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ar_text as ar  # noqa: E402  the one Arabic fold
from net_url import quote_url  # a url that carries text is quoted before it reaches the network

ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = 'match_team_numbers.json'
UA = ('Mozilla/5.0 (Linux; Android 11) AppleWebKit/537.36 (KHTML, like Gecko) '
      'Chrome/120.0 Mobile Safari/537.36')
SEASON_MAX_AGE_S = 7 * 24 * 3600
# A name match that is not exact must clear both bars: a floor, and a margin over the runner-up.
# The floor is what a test enforces on the committed file, so no one has to read the matches by eye.
SIMILAR_FLOOR = 0.90
SIMILAR_MARGIN = 0.05

S_TABLE = 'competition_standings.json (365scores standings)'
S_SEASON = '365scores standings response (competitions[].seasons[])'
S_H2H = 'match_h2h.json (FotMob head-to-head block)'
S_CROSS = 'ys_365_crosswalk.json'
S_ALIAS = 'data/club_name_aliases.json'


def load(name, default=None):
    try:
        with open(os.path.join(ROOT, name), encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return default


def norm(s):
    return ar.fold(s, form=None, lower=False, keep='all')


def same_club_name(a, b):
    """Are these two spellings one club name? The shared comparison form for a name a person reads.

    2026-12-10: a fixture side was matched to a standings row with `norm`, which keeps the spaces, so
    «لو مان» never met the table's «لومان» and the row was found by the curated alias map instead (3
    sides), and «بودو/جليمت» by the fuzzy matcher (1 side). Measured on `match_team_numbers.json` of
    2026-12-10 over the 1398 sides that have a table: 4 sides change, and all 4 are the same row found
    by name instead of by alias or similarity - 0 sides gain a table row, 0 lose one, 0 become
    ambiguous. The similarity step below keeps `norm` on purpose: feeding a matcher a space-stripped
    string moves its ratios, and folding it too dropped «سيلتا فيجو» from a match it finds today and
    added «سيسكا - صوفيا» to one it does not.
    """
    ka, kb = ar.name_key(a), ar.name_key(b)
    return bool(ka) and ka == kb


def rows_of(comp):
    """Every row of every table of a competition, each tagged with its table index."""
    out = []
    for ti, t in enumerate(comp.get('tables') or []):
        for r in t.get('rows') or []:
            out.append((ti, r))
    return out


def alias_index(alias_doc):
    """norm(alias) -> list of (canonical, competitions|None)."""
    idx = {}
    for entry in (alias_doc or {}).get('clubs') or []:
        can = entry.get('canonical')
        if not can:
            continue
        comps = entry.get('competitions') or None
        for a in [can] + list(entry.get('aliases') or []):
            idx.setdefault(norm(a), []).append((can, comps))
    return idx


def resolve(name, comp_ar, table_rows, cross_by_c365, team_id, aliases):
    """Return (row, how) or (None, reason).

    how: 'id' | 'name' | 'alias' | 'similar'. reason: 'missing' | 'ambiguous'.
    """
    c365 = cross_by_c365.get(str(team_id))
    if c365:
        for ti, r in table_rows:
            if str(r.get('source_competitor_id')) == str(c365):
                return ti, r, 'id'
    n = norm(name)
    exact = [(ti, r) for ti, r in table_rows if same_club_name(name, r.get('name_ar'))]
    if len(exact) == 1:
        return exact[0][0], exact[0][1], 'name'
    if len(exact) > 1:
        return None, None, 'ambiguous'
    # curated aliases, scoped to this competition when the entry says so
    for can, comps in aliases.get(n) or []:
        if comps and comp_ar not in comps:
            continue
        hit = [(ti, r) for ti, r in table_rows if same_club_name(can, r.get('name_ar'))]
        if len(hit) == 1:
            return hit[0][0], hit[0][1], 'alias'
    # unique high similarity, same competition only
    scored = []
    for ti, r in table_rows:
        ratio = difflib.SequenceMatcher(None, n, norm(r.get('name_ar'))).ratio()
        if ratio >= SIMILAR_FLOOR:
            scored.append((ratio, ti, r))
    scored.sort(key=lambda x: -x[0])
    margin = (scored[0][0] - scored[1][0]) if len(scored) > 1 else 1.0
    if len(scored) == 1 or (len(scored) > 1 and margin >= SIMILAR_MARGIN):
        ti, r = scored[0][1], scored[0][2]
        r = dict(r, _match_ratio=round(scored[0][0], 3), _match_margin=round(margin, 3))
        return ti, r, 'similar'
    return None, None, ('ambiguous' if scored else 'missing')


def side_block(row, comp_ar, season, comp_source_url, how):
    out = {
        'name_ar': row.get('name_ar'),
        'position': row.get('rank'),
        'played': row.get('played'),
        'won': row.get('won'),
        'drawn': row.get('drawn'),
        'lost': row.get('lost'),
        'goals_for': row.get('goals_for'),
        'goals_against': row.get('goals_against'),
        'points': row.get('points'),
        'competition_ar': comp_ar,
        'season': season,
        'source': S_TABLE,
        'source_url': comp_source_url,
        'matched_by': how,
    }
    if how == 'similar':
        out['match_ratio'] = row.get('_match_ratio')
        out['match_margin'] = row.get('_match_margin')
    return out


def h2h_rows(entry, team_names):
    """Last five meetings, newest first, only rows with a date, a competition and a score."""
    if not entry:
        return [], {'state': 'not_probed'}
    rows, dropped = [], []
    for m in entry.get('matches') or []:
        if m.get('score_home') is None or m.get('score_away') is None:
            dropped.append({'reason': 'no score', 'utc': m.get('utc')})
            continue
        comp = m.get('league_ar')
        if not comp:
            dropped.append({'reason': 'no Arabic competition name', 'utc': m.get('utc'),
                            'league_latin': m.get('league_latin')})
            continue
        rows.append({
            'utc': m.get('utc'),
            'date': (m.get('utc') or '')[:10],
            'home_ar': m.get('home_ar'),
            'away_ar': m.get('away_ar'),
            'score_home': m.get('score_home'),
            'score_away': m.get('score_away'),
            'competition_ar': comp,
        })
    rows.sort(key=lambda r: r.get('utc') or '', reverse=True)
    return rows[:5], {'state': entry.get('state'), 'dropped': dropped[:10],
                      'finished_matches': entry.get('finished_matches')}


def fetch_season(comp_id):
    url = ('https://webws.365scores.com/web/standings/?appTypeId=5&langId=27'
           '&timezoneName=Egypt&userCountryId=63&competitions=%s' % comp_id)
    req = urllib.request.Request(quote_url(url), headers={'User-Agent': UA, 'Accept-Language': 'ar,en;q=0.8'})
    with urllib.request.urlopen(req, timeout=25) as r:
        doc = json.loads(r.read())
    for st in doc.get('standings') or []:
        num = st.get('seasonNum')
        for c in doc.get('competitions') or []:
            if str(c.get('id')) != str(comp_id):
                continue
            for s in c.get('seasons') or []:
                if s.get('num') == num:
                    return {'name': s.get('name'), 'season_num': num, 'source_url': url}
    return None


def main():
    write = '--write' in sys.argv
    no_fetch = '--no-fetch' in sys.argv
    limit = None
    only = None
    for i, a in enumerate(sys.argv):
        if a == '--limit':
            limit = int(sys.argv[i + 1])
        if a == '--only-match':
            only = sys.argv[i + 1]

    centre = load('match_center.json') or {}
    fixtures = centre.get('matches') or []
    standings = (load('competition_standings.json') or {}).get('competitions') or {}
    cross = {str(p['ys_id']).replace('ys:', ''): p['c365']
             for p in (load('ys_365_crosswalk.json') or {}).get('pairs') or []}
    aliases = alias_index(load('data/club_name_aliases.json') or {})
    h2h = {v['match_key']: v for v in (load('match_h2h.json') or {}).get('fixtures') or []
           if v.get('match_key')}
    old = load(OUT) or {}
    season_cache = dict(old.get('seasons') or {})
    now = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
    now_s = time.time()

    matches, counts = [], {'fixtures': 0, 'with_table': 0, 'no_table': 0,
                           'one_side_missing': 0, 'ambiguous': 0,
                           'with_h2h': 0, 'h2h_empty': 0, 'no_match_key': 0}
    used_comps = {}

    for rec in fixtures:
        key = rec.get('match_key') or ''
        if not key or len(key.split('|')) != 4:
            counts['no_match_key'] += 1
            continue
        if only and key != only:
            continue
        if limit and len(matches) >= limit:
            break
        comp_ar = rec.get('competition_ar')
        comp = standings.get(comp_ar) or {}
        table_rows = rows_of(comp)
        used_comps.setdefault(comp_ar, comp.get('competition_id'))

        season = (season_cache.get(comp_ar) or {}).get('name')
        entry = {'match_key': key, 'kickoff_utc': rec.get('kickoff_utc'),
                 'competition_ar': comp_ar, 'home_ar': rec.get('home_ar'),
                 'away_ar': rec.get('away_ar')}

        if not table_rows:
            entry['state'] = 'no_table'
            counts['no_table'] += 1
        else:
            hti, hrow, hhow = resolve(rec.get('home_ar'), comp_ar, table_rows, cross,
                                      rec.get('home_team_id'), aliases)
            ati, arow, ahow = resolve(rec.get('away_ar'), comp_ar, table_rows, cross,
                                      rec.get('away_team_id'), aliases)
            if hrow is not None and arow is not None and hti != ati:
                # two group tables are two tables: a position in Group A is not a position in Group B
                hrow = arow = None
                hhow = ahow = 'ambiguous'
            if hrow is None or arow is None:
                entry['state'] = 'ambiguous' if 'ambiguous' in (hhow, ahow) else 'one_side_missing'
                counts[entry['state']] += 1
            else:
                entry['state'] = 'table'
                entry['home'] = side_block(hrow, comp_ar, season, comp.get('source_url'), hhow)
                entry['away'] = side_block(arow, comp_ar, season, comp.get('source_url'), ahow)
                counts['with_table'] += 1

        hrows, hmeta = h2h_rows(h2h.get(key) or pick_legacy(h2h, rec), None)
        if hrows:
            entry['head_to_head'] = {'last5': hrows, 'source': S_H2H, **hmeta}
            counts['with_h2h'] += 1
        else:
            entry['head_to_head_absent'] = 'not_probed'
            counts['h2h_empty'] += 1

        matches.append(entry)
        counts['fixtures'] += 1

    # ---- season names: read from 365 itself, one GET per competition, cached by competition
    seasons = {}
    if not no_fetch:
        for comp_ar, comp_id in sorted(used_comps.items(), key=lambda x: str(x[1])):
            cached = season_cache.get(comp_ar) or {}
            age = now_s - _epoch(cached.get('read_at_utc'))
            if cached.get('name') and age < SEASON_MAX_AGE_S:
                seasons[comp_ar] = cached
                continue
            if not comp_id:
                if cached.get('name'):
                    seasons[comp_ar] = cached
                continue
            try:
                got = fetch_season(comp_id)
            except Exception as e:  # a fetch that fails keeps what an earlier read proved
                print('SEASON %s (%s) unreadable: %s' % (comp_ar, comp_id, e))
                if cached.get('name'):
                    seasons[comp_ar] = cached
                continue
            if got and got.get('name'):
                got['read_at_utc'] = now
                seasons[comp_ar] = got
                print('SEASON %s -> %s' % (comp_ar, got['name']))
            elif cached.get('name'):
                seasons[comp_ar] = cached
            time.sleep(1.0)
    else:
        seasons = {k: v for k, v in season_cache.items() if v.get('name')}

    # stamp the season onto the blocks built above; a block whose season is unknown is withdrawn,
    # because a row with no season is a number the reader cannot place
    withdrawn = 0
    for e in matches:
        if e.get('state') != 'table':
            continue
        s = (seasons.get(e['competition_ar']) or {}).get('name')
        if not s:
            for k in ('home', 'away'):
                e.pop(k, None)
            e['state'] = 'season_unknown'
            withdrawn += 1
            continue
        for k in ('home', 'away'):
            e[k]['season'] = s
            e[k]['season_source'] = S_SEASON
    if withdrawn:
        counts['with_table'] -= withdrawn
        counts['season_unknown'] = withdrawn

    doc = {
        'schema': 1,
        'block': 'match_team_numbers',
        'updated_at': now,
        'note': ('Per fixture: each team\'s row in its competition\'s table, and the last five '
                 'meetings between the two sides. Key is the canonical match_key the app '
                 'computes. A table block is written only when BOTH teams resolve inside ONE '
                 'table of the fixture\'s competition; otherwise state says why (no_table, '
                 'one_side_missing, ambiguous, season_unknown) and no half-comparison is '
                 'written. Every row carries its competition and season. Nothing is derived: '
                 'goal difference is not in the source and is not computed. The head-to-head '
                 'source carries no venue, so no venue is written. head_to_head_absent says the '
                 'meetings were not read for this fixture (not_probed), never that there are none.'),
        'sources': {
            'table': S_TABLE,
            'season': S_SEASON,
            'head_to_head': S_H2H,
            'identity': S_CROSS,
            'spellings': S_ALIAS,
        },
        'counts': counts,
        'seasons': seasons,
        'matches': matches,
    }

    # Owner 2026-12-08 (parent): this file printed names straight from the source and called neither table, so a
    # name corrected in every other file stayed wrong here - measured on the served rows, applying the two tables
    # renames 99 values. Same order as the other lanes: the string table first, then one name per team id.
    _names = name_corrections.apply(matches)
    if _names:
        print('name corrections applied: %d value(s)' % _names)
    _team_names = team_names.apply(matches, centre=True)
    if _team_names:
        print('team names unified: %d value(s)' % _team_names)

    print(json.dumps(counts, ensure_ascii=False))
    if write:
        with open(os.path.join(ROOT, OUT), 'w', encoding='utf-8') as f:
            json.dump(doc, f, ensure_ascii=False, indent=1)
        print('wrote %s (%d matches)' % (OUT, len(matches)))


def _epoch(ts):
    if not ts:
        return 0
    try:
        return time.mktime(time.strptime(ts, '%Y-%m-%dT%H:%M:%SZ')) - time.timezone
    except Exception:
        return 0


def pick_legacy(mapping, rec):
    """The h2h block is keyed by the old key form for older fixtures; legacy_keys is the bridge."""
    for k in rec.get('legacy_keys') or []:
        if k in mapping:
            return mapping[k]
    return None


if __name__ == '__main__':
    main()
