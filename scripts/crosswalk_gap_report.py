#!/usr/bin/env python3
"""Which fixtures in the build window have no ys->365 id pair, and which side is missing.

2026-12-10 04:34 Cairo. The resolver already tries the exact id pair first
(`resolve()` in build_expected_lineups.py: both ys ids through ys_365_crosswalk, one game in the day carrying that
pair, kickoff not required to agree). What it cannot do is resolve a side the crosswalk has never seen: it falls
back to names, and a name that disagrees in the source is a lost fixture. Measured on the published file of
2026-12-09T23:08Z, the crosswalk held 392 pairs generated 2026-12-07T19:10Z, and of the 110 fixtures inside the
three-day window only 54 had both sides resolved.

So the crosswalk is the input that decides how often the exact rule can fire, and until this report there was no
number for it: every row that had a game id said `carried_from_previous_build`, which is how the id got onto the
row and not how the fixture was resolved.

This report answers one question per fixture in the window: do both ys ids resolve, one, or neither - and names the
sides that do not, so the pairs can be added once instead of being rediscovered match by match.
"""
import argparse
import datetime as dt
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import backfill_scores as b365  # noqa: E402  canon_ids, parse_iso
import build_expected_lineups as bel  # noqa: E402  window_action, the one window this lane builds

OUT = os.path.join(ROOT, 'data', 'crosswalk_gaps.json')
SCHEMA = 'crosswalk-gaps/1'


def load(path, default):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def crosswalk(path=None):
    """{ys id: 365 competitor id} from the pairs the crosswalk actually resolved."""
    doc = load(path or os.path.join(ROOT, 'ys_365_crosswalk.json'), {})
    return {str(p.get('ys_id')): str(p.get('c365'))
            for p in (doc.get('pairs') or []) if p.get('ys_id') and p.get('c365')}


def report(centre, cross, now, days=3, past_hours=24, keep_hours=24):
    """(counts, rows) for every fixture inside the window the builder reads."""
    counts = {'fixtures': 0, 'both': 0, 'one_side': 0, 'neither': 0, 'missing_sides': 0}
    rows = []
    for row in centre.get('matches') or []:
        t = b365.parse_iso(row.get('kickoff_utc'))
        if bel.window_action(t, now, past_hours, keep_hours, days) == 'skip':
            continue
        counts['fixtures'] += 1
        h, a = b365.canon_ids(row)
        have = [bool(cross.get(h)), bool(cross.get(a))]
        counts['both' if all(have) else ('one_side' if any(have) else 'neither')] += 1
        for side, ys_id, name in (('home', h, row.get('home_ar')), ('away', a, row.get('away_ar'))):
            if cross.get(ys_id):
                continue
            counts['missing_sides'] += 1
            rows.append({'match_key': row.get('match_key'), 'kickoff_utc': row.get('kickoff_utc'),
                         'competition_ar': row.get('competition_ar'), 'side': side,
                         'ys_id': ys_id, 'name_ar': name,
                         'other_side_resolved': bool(cross.get(a if side == 'home' else h))})
    rows.sort(key=lambda r: (r['competition_ar'] or '', r['kickoff_utc'] or '', r['side']))
    return counts, rows


def missing_ids(rows):
    """{ys id: {'name_ar', 'sides': n, 'competitions': [...]}} - one entry per club, not per fixture."""
    out = {}
    for r in rows:
        e = out.setdefault(str(r['ys_id']), {'ys_id': str(r['ys_id']), 'name_ar': r['name_ar'], 'fixtures': 0,
                                             'competitions': []})
        e['fixtures'] += 1
        if r['competition_ar'] and r['competition_ar'] not in e['competitions']:
            e['competitions'].append(r['competition_ar'])
    return dict(sorted(out.items(), key=lambda kv: -kv[1]['fixtures']))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--days', type=int, default=3, help='the same window the builder reads')
    ap.add_argument('--past-hours', type=int, default=24)
    ap.add_argument('--keep-hours', type=int, default=24)
    ap.add_argument('--now', default=None, help='ISO instant to measure at; defaults to now')
    ap.add_argument('--centre', default=os.path.join(ROOT, 'match_center.json'))
    ap.add_argument('--crosswalk', default=None)
    ap.add_argument('--write', action='store_true')
    a = ap.parse_args()
    now = b365.parse_iso(a.now) if a.now else dt.datetime.now(dt.timezone.utc)
    centre = load(a.centre, {})
    cross = crosswalk(a.crosswalk)
    counts, rows = report(centre, cross, now, a.days, a.past_hours, a.keep_hours)
    ids = missing_ids(rows)
    doc = {'schema': SCHEMA,
           'note': ('Which fixtures inside the build window have no ys->365 pair, and which side is missing. '
                    'A missing side sends the resolver to the names, and a name the source spells differently is '
                    'a fixture lost. `measured_from: ys_365_crosswalk + match_center, at this instant`.'),
           'measured_from': 'ys_365_crosswalk + match_center, at this instant',
           'generated_at': now.isoformat().replace('+00:00', 'Z'),
           'window': {'days': a.days, 'past_hours': a.past_hours, 'keep_hours': a.keep_hours},
           'counts': counts,
           'missing_ids': list(ids.values()),
           'rows': rows}
    if a.write:
        with open(OUT, 'w', encoding='utf-8') as f:
            json.dump(doc, f, ensure_ascii=False, indent=1)
            f.write('\n')
        print('wrote %s' % os.path.relpath(OUT, ROOT))
    print('window fixtures: %(fixtures)d | both sides %(both)d | one side %(one_side)d | neither %(neither)d'
          % counts)
    print('missing sides: %d over %d clubs' % (counts['missing_sides'], len(ids)))
    for e in list(ids.values())[:15]:
        print('  %-12s %-28s %d fixture(s)  %s' % (e['ys_id'], e['name_ar'], e['fixtures'],
                                                   ', '.join(e['competitions'][:2])))
    return 0


if __name__ == '__main__':
    sys.exit(main())
