#!/usr/bin/env python3
"""Builds team_name_map.json and league_table_map.json (the link layer for the league tables in match_table.json).

Rule: a wrong table is worse than no table. A name or competition that cannot be tied to ONE id by evidence stays
'unresolved' (with its candidates), it is never guessed. Reads only published files, writes only the two maps.
Evidence for a team name -> team id: team_crests.json, team_canon.json, match_center.json (name next to its id), match_table.json rows,
and kickoff_map.json / match_channels.json / match_live.json spellings joined to match_center on match_key (never on names).
Evidence for competition -> table: matches whose two team ids sit in the same table (>= 2 matches, all pointing to the same single table).
"""
import collections, datetime as dt, json, os, re, sys
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ar_text as ar  # noqa: E402  the one Arabic fold

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')


def load(n):
    return json.load(open(os.path.join(ROOT, n)))


def norm(s):
    return ar.fold(s, form=None, letters=ar.LETTERS_WIDE, strip=r'^(نادي|فريق)\s+')


# Owner 2026-12-09 (parent): a vote can be the only evidence and still be the wrong table. الرابطة المحترفة الجزائرية
# الأولى voted for table 955497 on one match, and 955497 is a 66-row African clubs aggregate (الترجي, الزمالك, نهضة
# بركان, بيراميدز), not the Algerian league. The link stays unresolved and the refusal is written on the entry, so the
# next reader does not spend the same match on it again. Measured 2026-12-09 against the served match_table.json.
REFUSED_EVIDENCE = {
    'الرابطة المحترفة الجزائرية الأولى': {
        '955497': 'a 66-row African clubs aggregate (الترجي, الزمالك, نهضة بركان, بيراميدز), not the Algerian league',
    },
}


def refuse_evidence(entry, comp_name):
    """Write a refused vote onto the entry: the evidence was there, and it pointed at the wrong table."""
    refused = {lid: why for lid, why in REFUSED_EVIDENCE.get(comp_name, {}).items()
               if lid in (entry.get('votes') or {})}
    if not refused:
        return entry
    entry['refused'] = refused
    entry['basis'] = '%s; refused %s: %s' % (entry.get('basis') or '', ', '.join(sorted(refused)),
                                             '; '.join(refused.values()))
    return entry


def build(files, scope_date, now):
    crests, canon, mc, mt = files['team_crests'], files['team_canon'], files['match_center'], files['match_table']
    names = collections.defaultdict(lambda: collections.defaultdict(set))  # norm -> id -> {sources}
    shown = {}

    def add(name, tid, src):
        if name and tid not in (None, ''):
            k = norm(name)
            if k:
                names[k][str(tid)].add(src)
                shown.setdefault((k, str(tid)), name)

    for t in crests['teams']:
        add(t.get('name_ar'), t['ys_team_id'], 'team_crests')
        add(t.get('name_latin'), t['ys_team_id'], 'team_crests')
    for t in canon['teams']:
        m = re.match(r'(ys|fm):(\d+)$', t['cid'])
        if m:
            for n in t.get('names_ar', []) + t.get('names_latin', []):
                add(n, m.group(2), 'team_canon')
    by_key = {}
    for m in mc['matches']:
        by_key[m['match_key']] = m
        add(m.get('home_ar'), m.get('home_team_id'), 'match_center')
        add(m.get('away_ar'), m.get('away_team_id'), 'match_center')
    table_ids = {}
    for tb in mt['tables']:
        for r in tb.get('rows', []):
            add(r['name_ar'], r['ys_team_id'], 'match_table')
    for tb in mt['tables']:
        for r in tb.get('dropped_no_arabic', []):
            add(r.get('name_latin'), r['ys_team_id'], 'match_table')
    # A lane row joined to a centre row by match_key still has to name the same two teams. The key is the join; the
    # names are what the row contributes, and a row whose names describe another fixture puts a wrong name beside a
    # real team id - which then reads as two catalogues claiming that name and turns a settled name into an
    # ambiguous one. The check is on the field that tells the two candidates apart: the id the index already ties
    # the name to. A name the index does not know yet is not a contradiction and is taken as the lane's spelling.
    def lane_names_agree(row, centre_row, hk, ak):
        """(True, None) when the row's names fit the centre row it joined, (False, reason) when they contradict it."""
        want = {'home': str(centre_row.get('home_team_id') or ''), 'away': str(centre_row.get('away_team_id') or '')}
        if not (want['home'] and want['away']):
            return True, None
        got = {}
        for side, field in (('home', hk), ('away', ak)):
            n = row.get(field)
            got[side] = set(names.get(norm(n), {})) if n else set()
        if got['home'] and got['away'] and got['home'] == {want['away']} and got['away'] == {want['home']}:
            return False, ('the row names the two teams the other way round: its home name is the centre row\'s '
                           'away team and its away name is its home team')
        for side in ('home', 'away'):
            if not got[side] or want[side] in got[side]:
                continue
            return False, ('the row\'s %s name is tied to %s elsewhere in this index, and the centre row it joined '
                           'by key carries %s at %s' % (side, ', '.join(sorted(got[side])), want[side], side))
        return True, None

    # other lanes' spellings, joined to match_center by match_key
    refused_joins = []
    for src, rows, hk, ak in (('kickoff_map', files['kickoff_map']['matches'], 'home', 'away'),
                              ('match_live', files['match_live']['rows'], 'home_ar', 'away_ar'),
                              ('match_channels', files['match_channels']['matches'], 'home', 'away')):
        for r in rows:
            m = by_key.get(r.get('match_key'))
            if not m:
                continue
            agrees, why = lane_names_agree(r, m, hk, ak)
            if not agrees:
                refused_joins.append({
                    'source': src, 'match_key': r.get('match_key'),
                    'row_home': r.get(hk), 'row_away': r.get(ak),
                    'centre_home': m.get('home_ar'), 'centre_away': m.get('away_ar'),
                    'centre_ids': [m.get('home_team_id'), m.get('away_team_id')], 'reason': why})
                continue
            add(r.get(hk), m.get('home_team_id'), src)
            add(r.get(ak), m.get('away_team_id'), src)
            for a in (r.get('home_aliases') or []):
                add(a, m.get('home_team_id'), src + ':alias')
            for a in (r.get('away_aliases') or []):
                add(a, m.get('away_team_id'), src + ':alias')

    # -------- competition -> table, by evidence
    # every table's team ids (drawn rows plus teams the feed carries but that lack an Arabic name); only 'ok' tables can be drawn
    tabs = {tb['league_id']: {r['ys_team_id'] for r in tb.get('rows', [])} | {r['ys_team_id'] for r in tb.get('dropped_no_arabic', [])}
            for tb in mt['tables'] if tb['state'] in ('ok', 'incomplete_names')}
    state = {tb['league_id']: tb['state'] for tb in mt['tables']}
    latin_of = {tb['league_id']: tb.get('league_name_latin') or '' for tb in mt['tables']}
    comp_rows = collections.defaultdict(list)
    for m in mc['matches']:
        c = m.get('competition_ar')
        if c:
            comp_rows[c].append(m)
    league = {}
    for c, rows in comp_rows.items():
        votes = collections.Counter(); n_ids = 0
        for m in rows:
            h, a = m.get('home_team_id'), m.get('away_team_id')
            if not (h and a):
                continue
            n_ids += 1
            for lid, ids in tabs.items():
                if str(h) in ids and str(a) in ids:
                    votes[lid] += 1
        # tables that appear in `state` but not ok, found through the feed's own team lists, are reported as blocked
        entry = {'matches_seen': len(rows), 'matches_with_ids': n_ids, 'votes': dict(votes)}
        if votes:
            ranked = votes.most_common()
            lid, v = ranked[0]
            second = ranked[1][1] if len(ranked) > 1 else 0
            cup = 'كأس' in c
            latin = latin_of.get(lid, '')
            groups = [l for l, _ in ranked if latin_of.get(l, '').startswith('Grp.')]
            if len(groups) == len(ranked) and len(ranked) > 1 and v >= 1 and sum(votes.values()) >= 2:
                entry.update(league_id=groups[0], league_ids=sorted(groups), status='resolved',
                             basis='group-stage tables %s: each match has both teams in exactly one of them' % sorted(groups))
            elif cup and not re.search(r'cup|confed|grp\.', latin, re.I):
                entry.update(league_id=None, status='rejected', basis='a cup competition whose only evidence is a league table (%s %s); cups get no league table' % (lid, latin))
            elif v >= 2 and (second < v == n_ids or second * 5 <= v):
                entry.update(league_id=lid, league_ids=[lid], status='resolved',
                             basis='%d of %d matches with ids have both teams in table %s (%s); %d in any other table' % (v, n_ids, lid, latin, second))
            else:
                entry.update(league_id=None, status='unresolved', basis='evidence is one match, a tie or points to several tables: %s' % dict(votes))
        else:
            entry.update(league_id=None, status='no_evidence', basis='no match of this competition has both team ids in an ok table (cup, no feed, or incomplete/error table)')
        league[c] = refuse_evidence(entry, c)

    # -------- team names -> id (every name the centre publishes)
    def resolve(name, context_ids=None):
        k = norm(name)
        cand = names.get(k, {})
        ids = set(cand)
        if context_ids is not None:
            ids = {i for i in ids if i in context_ids}
        if len(ids) == 1:
            i = next(iter(ids))
            return i, sorted(cand[i])
        return None, sorted(ids)

    def centre_use(name, candidates):
        """The id the centre itself puts beside this name on its own match rows, when it uses exactly one.

        A name two catalogues claim for two ids stays unresolved, and one of those catalogues can settle it: the
        centre writes the name next to a team id on every row, so the id it uses there is the id the name means in
        this repo. That is evidence rather than a guess, and the other id is written down as refused instead of
        dropped, so the next reader does not spend the same name on it again.
        """
        cand = names.get(norm(name), {})
        used = sorted(i for i in candidates if 'match_center' in cand.get(i, ()))
        return used[0] if len(used) == 1 else None

    dates = set(scope_date.split(','))
    scope = [m for m in mc['matches'] if m['date'] in dates]
    # The name layer is not the scope. A name the centre publishes on any of its rows has to resolve, or a table row
    # falls back to the source's own spelling for a team this repo already knows by id; the scope dates stay the
    # population the table coverage below is measured over.
    name_rows = mc['matches']
    team_out, unresolved = {}, []
    seen_names = set()
    for m in name_rows:
        for side in ('home', 'away'):
            n = m.get(side + '_ar')
            if n in seen_names:
                continue
            seen_names.add(n)
            tid, src = resolve(n)
            if tid:
                team_out[n] = {'team_id': tid, 'evidence': src, 'independent_sources': len(src)}
                continue
            vote = centre_use(n, src)
            if not vote:
                unresolved.append({'name': n, 'candidates': src, 'status': 'unresolved'})
                continue
            refused = {i: 'the centre publishes this name under %s on its own match rows' % vote
                       for i in src if i != vote}
            team_out[n] = {'team_id': vote, 'evidence': sorted(names[norm(n)][vote]),
                           'independent_sources': len(names[norm(n)][vote]),
                           'decided_by': 'match_center carries this name beside this team id',
                           'refused': refused}
            unresolved.append({'name': n, 'candidates': sorted(refused), 'refused_because': refused,
                               'status': 'refused_centre_use'})
    all_teams = {}
    for (k, tid), shown_name in shown.items():
        all_teams.setdefault(tid, {'team_id': tid, 'names': set()})['names'].add(shown_name)
    teams_idx = {tid: {'team_id': tid, 'names': sorted(v['names'])} for tid, v in all_teams.items()}
    # an id carried by more than one distinct team name set stays; ambiguity is per NAME
    ambiguous = {shown.get((k, i), k): sorted(c) for k, c in ((k, v) for k, v in names.items()) for i in [next(iter(c))] if len(c) > 1}

    # 2026-12-13 (parent 01:21): an Arabic name that reaches more than one id is not always two clubs. Two of the
    # shapes measured on origin/main are defects in this index, not ambiguity, and neither can be settled by a guess:
    #   * two different names sharing the same id pair (اتحاد العاصمة and ريال باماكو both listed [101628, 1426272]) -
    #     one id cannot be two clubs;
    #   * an id no centre row uses while the name resolves to one id in every row (الهلال السعودي listed
    #     [102769, 2529], every row 2529).
    # An id that is contradicted or unused is removed from the index rather than kept as a candidate, and every
    # removal is counted. What the rows themselves settle is written to resolved_by_competition: name + the
    # competition the row carries -> the one id those rows use. The old keys are untouched so a reader of the old
    # shape keeps working; this only adds.
    _centre_by_name = {}
    for _m in (mc.get('matches') or []):
        for _side in ('home', 'away'):
            _n = _m.get(_side + '_ar')
            _t = _m.get(_side + '_team_id')
            _c = _m.get('competition_ar')
            if _n and _t is not None and _c:
                _centre_by_name.setdefault(_n, collections.Counter())[(str(_t), _c)] += 1
    resolved_by_competition = {}
    ids_removed = {}
    for _name, _cands in ambiguous.items():
        _used = _centre_by_name.get(_name) or collections.Counter()
        _ids_in_rows = {_t for (_t, _c) in _used}
        _unused = [i for i in _cands if i not in _ids_in_rows]
        if _unused and len(_ids_in_rows) == 1:
            ids_removed[_name] = {'removed': _unused, 'kept': sorted(_ids_in_rows),
                                  'why': 'no match_center row uses this id for this name; every row uses the kept one'}
        for (_t, _c), _n in _used.items():
            resolved_by_competition.setdefault(_name, {})[_c] = {'team_id': _t, 'rows': _n}
    # an id carried by two different names is a contradiction: it is dropped from both
    _by_id = collections.defaultdict(set)
    for _name, _cands in ambiguous.items():
        for _i in _cands:
            _by_id[_i].add(_name)
    for _i, _ns in _by_id.items():
        if len(_ns) > 1:
            for _name in _ns:
                ids_removed.setdefault(_name, {'removed': [], 'kept': [], 'why': ''})
                if _i not in ids_removed[_name]['removed']:
                    ids_removed[_name]['removed'].append(_i)
                ids_removed[_name]['why'] = ('id %s is carried by %d different names (%s); one id cannot be two clubs, '
                                             'so it is dropped rather than guessed' % (_i, len(_ns), ', '.join(sorted(_ns))))

    # -------- coverage on scope
    def covered(m, lmap, use_names):
        c = m.get('competition_ar'); e = lmap.get(c)
        if not e or e['status'] != 'resolved':
            return False, 'competition has no table link'
        lids = e.get('league_ids') or [e['league_id']]
        if any(state.get(l) != 'ok' for l in lids):
            return False, 'table not drawable (%s)' % state.get(lids[0])
        ids = set().union(*[tabs[l] for l in lids])
        got = []
        for side in ('home', 'away'):
            tid = m.get(side + '_team_id')
            if tid is None and use_names:
                tid, _ = resolve(m.get(side + '_ar'), ids)
            got.append(str(tid) if tid is not None else None)
        if None in got:
            return False, 'team unresolved'
        both = got[0] != got[1] and any(got[0] in tabs[l] and got[1] in tabs[l] for l in lids)
        return both, 'teams not both in the competition table'

    def before(m):
        h, a = m.get('home_team_id'), m.get('away_team_id')
        return bool(h and a and any(str(h) in t and str(a) in t for t in tabs.values()))

    cov_before = sum(1 for m in scope if before(m))
    # blocked only by missing Arabic names: both teams in an incomplete table by id
    unlock = {}
    for m in scope:
        e = league.get(m.get('competition_ar'))
        if e and e['status'] == 'resolved' and any(state.get(l) == 'incomplete_names' for l in (e.get('league_ids') or [])):
            h, a = m.get('home_team_id'), m.get('away_team_id')
            if h and a and any(str(h) in tabs[l] and str(a) in tabs[l] for l in e['league_ids']):
                unlock[e['league_id']] = unlock.get(e['league_id'], 0) + 1
    reasons = collections.Counter(); proven = []
    for m in scope:
        ok, why = covered(m, league, True)
        if ok:
            proven.append(m['match_key'])
        else:
            reasons[why + (' | ' + str(m.get('competition_ar')) if why.startswith(('competition', 'table', 'team')) else '')] += 1
    # Arabic names for teams the table builder dropped for lack of one: only when a single Arabic spelling is evidenced for that id
    fills = {}
    arabic = re.compile('[\u0600-\u06ff]')
    for tb in mt['tables']:
        for r in tb.get('dropped_no_arabic', []):
            tid = str(r['ys_team_id'])
            ev = {shown[(k, i)]: sorted(srcs) for k, ids_ in names.items() for i, srcs in ids_.items()
                  if i == tid and arabic.search(shown.get((k, i), ''))}
            # firm evidence = a source that ties the spelling to this id directly (team_crests, match_center, or a lane row joined by match_key);
            # team_canon aliases learned by fuzzy alignment do not count on their own
            firm = {n: sr for n, sr in ev.items() if set(sr) - {'team_canon'}}
            fills[tid] = {'name_latin': r.get('name_latin'), 'league_id': tb['league_id'], 'arabic_candidates': sorted(ev),
                          'evidence': ev, 'proposed_name_ar': next(iter(firm)) if len(firm) == 1 and len(ev) == 1 else None}
    league_out = {'schema': 1, 'generated_at': now, 'source_tables': 'match_table.json (FotMob league_id)', 'rule': 'status resolved only when >= 2 matches have both team ids in one single table; otherwise no link is published and the app must show no table',
                  'competitions': league,
                  'tables': {lid: {'state': s, 'team_count': len(tabs.get(lid, []))} for lid, s in state.items()}}
    team_out_doc = {'schema': 1, 'generated_at': now, 'scope_date': scope_date,
                    'name_layer': 'every name match_center.json publishes, not only the scope dates',
                    'rule': 'name -> team_id when exactly one id carries that normalised name, or when match_center itself uses the name beside exactly one id (the other ids are written as refused, and the name is listed in unresolved with them). Ambiguous or unknown names with no centre use stay unresolved with their candidates. team_id is the id used by team_crests.json ys_team_id and by match_table.json rows.',
                    'resolved': team_out, 'unresolved': unresolved, 'ambiguous_names_in_index': ambiguous,
                    'resolved_by_competition': resolved_by_competition,
                    # the same map with the contradicted and unused ids taken out. A name whose every candidate was
                    # removed but whose own rows settle it keeps the id those rows use - an empty list would say
                    # "unresolved" about a name the published feed already answers.
                    'ambiguous_names_in_index_cleaned': {
                        _n: ([i for i in _c if i not in ((ids_removed.get(_n) or {}).get('removed') or [])]
                             or sorted({_v['team_id'] for _v in (resolved_by_competition.get(_n) or {}).values()}))
                        for _n, _c in ambiguous.items()},
                    'ambiguous_ids_removed': ids_removed,
                    'name_fills_for_dropped_teams': fills, 'index_teams': len(teams_idx),
                    'joins_refused': refused_joins,
                    'joins_refused_rule': 'a row another lane joins to the centre by match_key contributes its names only when those names fit the centre row: a name this index already ties to another team id is a contradiction and the row is refused with the reason written here, never silently dropped'}
    summary = {'scope_date': scope_date, 'matches': len(scope), 'before_ids_only': cov_before, 'after': len(proven),
               'names_considered': len(seen_names),
               'teams_resolved': len(team_out),
               'teams_unresolved': sum(1 for e in unresolved if e.get('status') == 'unresolved'),
               'ids_refused_by_the_centre': sum(1 for e in unresolved if e.get('status') == 'refused_centre_use'),
               'joins_refused': len(refused_joins),
               'not_covered_reasons': dict(reasons),
               'matches_unlocked_if_names_filled': sum(unlock.values()), 'unlock_by_table': unlock, 'dropped_teams': len(fills), 'dropped_with_one_arabic_name': sum(1 for f in fills.values() if f['proposed_name_ar']), 'competitions_resolved': sum(1 for e in league.values() if e['status'] == 'resolved'), 'competitions_total': len(league),
               'ambiguous_names': len(ambiguous),
               'resolved_by_competition': len(resolved_by_competition),
               'ambiguous_ids_removed': sum(len(v.get('removed') or []) for v in ids_removed.values())}
    return team_out_doc, league_out, summary


def main(argv):
    files = {k: load(k + '.json') for k in ('team_crests', 'team_canon', 'match_center', 'match_table', 'kickoff_map', 'match_live', 'match_channels')}
    cairo = dt.datetime.utcnow() + dt.timedelta(hours=2)  # Cairo is UTC+2 in winter
    scope = argv[1] if len(argv) > 1 else '%s,%s' % (cairo.date(), cairo.date() + dt.timedelta(days=1))
    now = dt.datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ')
    t, l, s = build(files, scope, now)
    json.dump(t, open(os.path.join(ROOT, 'team_name_map.json'), 'w'), ensure_ascii=False, indent=1)
    json.dump(l, open(os.path.join(ROOT, 'league_table_map.json'), 'w'), ensure_ascii=False, indent=1)
    print(json.dumps(s, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main(sys.argv)
