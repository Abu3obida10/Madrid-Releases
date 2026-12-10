#!/usr/bin/env python3
"""Fail a publish when a bound team id carries a country its competition cannot have.

Owner 2026-12-07: a Saudi first-division fixture (الوحدة v النجمة) had both sides bound to foreign clubs. The
shared-Arabic-name set could not see it, because النجمة is a single-name club. So the check cannot be name-based.
It compares the country an id carries with the country its competition is declared to belong to.

Two inputs, both data, no page reads at run time:
  team_country.json        ys id -> country, harvested once from each club's own ysscores page h1
                           ("<club>  - <country>"), with the url and h1 kept on every entry.
  competition_country.json competition -> declared kind and country, plus any foreign countries that
                           legitimately enter it (Welsh clubs in the English pyramid, FC Andorra in the Copa del
                           Rey). Declared by hand on purpose: measuring the country from the clubs in a
                           competition lets the defect vote on its own verdict - the Kuwaiti league read as
                           cross-border because two foreign ids were sitting in it.

Rules:
  national       a side's id country must equal the declared country or be in also_allowed.
  continental /  not judged by country. Counted and printed so the skip is visible, never silent.
  international
  unknown id     HARD FAILURE. A check that passes because it could not see is the thing this exists to stop.
  undeclared     HARD FAILURE. A new competition must be declared before it can publish.

Usage:
  team_country_gate.py --centre match_center.json [--countries team_country.json]
                       [--competitions competition_country.json] [--strict] [--selftest]
Exit 1 in --strict on any mismatch, unknown id or undeclared competition.
"""
import argparse, collections, json, sys

from write_attempt import record_refusal  # the one attempt record every guard writes


def load(path, key=None):
    raw = json.load(open(path, encoding='utf-8'))
    if key:
        raw = raw.get(key) or {}
    return raw


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--centre', default='match_center.json')
    ap.add_argument('--countries', default='team_country.json')
    ap.add_argument('--competitions', default='competition_country.json')
    ap.add_argument('--strict', action='store_true')
    ap.add_argument('--baseline', default=None,
                    help='a recorded set of known failures, one per line as kind|match_key|side. A failure '
                         'not in the file still fails the run, and a baseline entry that no longer fails also '
                         'fails the run, so the file can only ever shrink by someone deleting a line on purpose')
    ap.add_argument('--selftest', action='store_true')
    a = ap.parse_args()

    if a.selftest:
        country = {102122: 'الإمارات', 101600: 'البحرين', 6354: 'السعودية', 1523707: 'السعودية', 316468: 'مصر', 101712: 'الكويت'}
        comp = {'دوري الدرجة الأولى السعودي': {'kind': 'national', 'country': 'السعودية'},
                'الدوري الكويتي': {'kind': 'national', 'country': 'الكويت'}}
        rows = [
            {'match_key': 'a', 'competition_ar': 'دوري الدرجة الأولى السعودي', 'home_ar': 'الوحدة', 'away_ar': 'النجمة', 'home_team_id': 102122, 'away_team_id': 101600},
            {'match_key': 'b', 'competition_ar': 'دوري الدرجة الأولى السعودي', 'home_ar': 'الوحدة', 'away_ar': 'النجمة', 'home_team_id': 6354, 'away_team_id': 1523707},
            {'match_key': 'c', 'competition_ar': 'الدوري الكويتي', 'home_ar': 'النصر', 'away_ar': 'الجهراء', 'home_team_id': 316468, 'away_team_id': 101712},
            {'match_key': 'd', 'competition_ar': 'دوري أبطال أوروبا', 'home_ar': 'x', 'away_ar': 'y', 'home_team_id': 316468, 'away_team_id': 101600},
        ]
        comp['دوري أبطال أوروبا'] = {'kind': 'continental'}
        bad = 0
        for r in rows:
            c = comp[r['competition_ar']]
            if c['kind'] != 'national':
                continue
            for side in ('home', 'away'):
                if country[r[side + '_team_id']] != c['country']:
                    bad += 1
        print('selftest: %d of 6 judged sides flagged (expect 3: two on a, one on c)' % bad)
        return 0 if bad == 3 else 1

    rows = load(a.centre, 'matches')
    teams = load(a.countries, 'teams')
    comps = load(a.competitions, 'competitions')
    country = {int(k): (v.get('country') if isinstance(v, dict) else v) for k, v in teams.items()}

    mismatches, unknown, undeclared, unbound, named_only_side = [], [], collections.Counter(), [], []
    skipped = collections.Counter()
    judged = 0
    for r in rows:
        cname = r.get('competition_ar') or ''
        c = comps.get(cname)
        if c is None:
            undeclared[cname] += 1
            continue
        if c.get('kind') != 'national':
            skipped[c.get('kind', 'unknown')] += 1
            continue
        want = c['country']
        allowed = {want} | set(c.get('also_allowed') or [])
        canon = (r.get('canon') or '').split('|')
        for side, pos in (('home', 1), ('away', 2)):
            tid = r.get(side + '_team_id')
            from_canon = False
            if not tid and len(canon) == 3 and canon[pos].startswith('ys:'):
                # no id on the row yet: the canon id is what fill_centre_team_ids writes next build, so judge it
                tid = int(canon[pos][3:])
                from_canon = True
            if not tid:
                # neither an id nor a canon id: the side is unbound and unnamed, which is a state the fill
                # cannot repair and the country check cannot judge. That must not pass silently.
                named_only = len(canon) == 3 and canon[pos].startswith('n:')
                (named_only_side if named_only else unbound).append({'match_key': r.get('match_key'), 'side': side,
                                'name_ar': r.get(side + '_ar'), 'competition_ar': cname,
                                'canon': r.get('canon')})
                continue
            got = country.get(int(tid))
            if not got:
                unknown.append({'match_key': r.get('match_key'), 'side': side, 'id': int(tid), 'from_canon': from_canon,
                                'name_ar': r.get(side + '_ar'), 'competition_ar': cname})
                continue
            judged += 1
            if got not in allowed:
                mismatches.append({'match_key': r.get('match_key'), 'side': side, 'id': int(tid), 'from_canon': from_canon,
                                   'name_ar': r.get(side + '_ar'), 'id_country': got,
                                   'competition_ar': cname, 'competition_country': want,
                                   'kickoff_utc': r.get('kickoff_utc'), 'status': r.get('status')})

    print('rows %d | sides judged %d | mismatches %d | ids with no country %d | sides with no id and no canon at all %d | sides named only, no id anywhere %d | undeclared competitions %d'
          % (len(rows), judged, len(mismatches), len(unknown), len(unbound), len(named_only_side), len(undeclared)))
    for kind, n in skipped.items():
        print('   not judged by country: %d row(s) in %s competitions' % (n, kind))
    by = collections.defaultdict(list)
    for m in mismatches:
        by[m['competition_ar']].append(m)
    for cname, ms in sorted(by.items(), key=lambda x: -len(x[1])):
        print(' %s (%d):' % (cname, len(ms)))
        for m in ms:
            print('    %s %s %s id %s%s carries %s, competition implies %s [%s]'
                  % (m['match_key'], m['side'], m['name_ar'], m['id'],
                     ' (canon only, no id on the row yet)' if m.get('from_canon') else '',
                     m['id_country'], m['competition_country'], m['status']))
    if unknown:
        print(' ids with no country (HARD FAILURE):')
        for u in unknown:
            print('    %s %s %s id %s [%s]' % (u['match_key'], u['side'], u['name_ar'], u['id'], u['competition_ar']))
    if named_only_side:
        print(' sides named only, no id anywhere (counted, not a country question; this is the null-id workstream):')
        for u in named_only_side[:5]:
            print('    %s %s %s [%s]' % (u['match_key'], u['side'], u['name_ar'], u['competition_ar']))
        if len(named_only_side) > 5:
            print('    ... and %d more' % (len(named_only_side) - 5))
    if unbound:
        print(' sides with no id and no canon at all (HARD FAILURE, the fill cannot repair these):')
        for u in unbound:
            print('    %s %s %s [%s] canon %s' % (u['match_key'], u['side'], u['name_ar'], u['competition_ar'], u['canon']))
    if undeclared:
        print(' undeclared competitions (HARD FAILURE):')
        for cname, n in undeclared.items():
            print('    %s (%d row(s))' % (cname, n))
    if not a.strict:
        return 0
    known = set()
    if a.baseline:
        with open(a.baseline, encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith('#'):
                    known.add(line)
    found = set()
    for m in mismatches:
        found.add('mismatch|%s|%s' % (m['match_key'], m['side']))
    for u in unknown:
        found.add('unknown|%s|%s' % (u['match_key'], u['side']))
    for u in unbound:
        found.add('unbound|%s|%s' % (u['match_key'], u['side']))
    for cname in undeclared:
        found.add('undeclared|%s|-' % cname)
    new = sorted(found - known)
    stale = sorted(known - found)
    if known or new or stale:
        print(' baseline: %d known, %d new, %d no longer failing' % (len(known), len(new), len(stale)))
        for k in new:
            print('    NEW FAILURE %s' % k)
        for k in stale:
            print('    BASELINE STALE %s (it passes now, delete the line)' % k)
    if new or stale:
        # 2026-12-11 (parent): a gate that fails the cycle and writes nothing leaves the centre looking like a file
        # nobody rebuilt. The refusal goes on the centre it judged, so the frozen file says what is holding it.
        record_refusal(a.centre, {}, 'not computed', 'not computed',
                       why='country gate: %d new failure(s), %d baseline line(s) stale' % (len(new), len(stale)))
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
