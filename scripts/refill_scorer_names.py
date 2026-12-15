#!/usr/bin/env python3
"""Name the goals that were written before player_names_ar.json knew them. No network, no guessing.

Why this exists (owner 2026-12-09): match_scorers.json is rebuilt when a match page is read, and a finished match is
never read again. player_names_ar.json is rebuilt on its own schedule. So a goal whose Arabic name landed in the map
after its row was written keeps `player_name_ar: null` for good - on 2026-12-09 that was 64 of the 92 unnamed goals,
including all three Atletico goals in Betis 6-5 Atletico that the screen showed without a name.

This pass closes that window and nothing else:
  * it reads the published file and the map, and touches no URL;
  * it fills a goal only when the map resolves it by the athlete id already in the row's photo, or by the exact Latin
    name already in the row - the same two keys build_match_scorers.fill_names_from_map uses;
  * a goal the map still cannot name keeps its reason and is counted, never transliterated and never guessed;
  * it refuses to write if the number of goals changed: a display fix that moved a count is the wrong kind of fix.

Usage: refill_scorer_names.py [--write] [--path match_scorers.json] [--map player_names_ar.json]
"""
import argparse
import json
import os
import sys
import time

ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_match_scorers as B  # noqa: E402


def tally(doc, by_name, by_id):
    """{goals, unnamed, rescuable, missing}: what the file says now, and how much of it the map could still name."""
    goals = unnamed = rescuable = 0
    for row in doc.get('rows') or []:
        for g in row.get('scorers') or []:
            goals += 1
            if (g.get('player_name_ar') or '').strip():
                continue
            unnamed += 1
            latin = (g.get('name_latin') or '').strip()
            aid = B.athlete_id_of(g.get('photo'))
            if (aid and aid in by_id) or (latin and latin.lower() in by_name):
                rescuable += 1
    return {'goals': goals, 'unnamed': unnamed, 'rescuable': rescuable,
            'missing': unnamed - rescuable}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--write', action='store_true')
    ap.add_argument('--path', default=B.OUT)
    ap.add_argument('--map', default=B.NAME_MAP)
    a = ap.parse_args(argv)

    with open(a.path, encoding='utf-8') as fh:
        doc = json.load(fh)
    by_name, by_id = B.load_name_map(a.map)
    before = tally(doc, by_name, by_id)

    filled, rows_touched = [], 0
    for row in doc.get('rows') or []:
        got = B.refill_names(row.get('scorers') or [], by_name, by_id)
        if got:
            rows_touched += 1
            filled.extend(got)
    after = tally(doc, by_name, by_id)
    if after['goals'] != before['goals']:
        raise SystemExit('refusing: the goal count moved %d -> %d' % (before['goals'], after['goals']))
    if after['unnamed'] != before['missing']:
        raise SystemExit('refusing: %d unnamed after a refill of %d rescuable goals'
                         % (after['unnamed'], before['rescuable']))

    report = {'path': a.path, 'map_entries': len(by_name), 'filled': len(filled), 'rows_touched': rows_touched,
              'before': before, 'after': after,
              'names': sorted(set(filled))}
    if filled and a.write:
        # 2026-12-15 (owner 02:00 Cairo): a refilled name lands in `scorers` after the build wrote the file, so the
        # copy in `goals` would keep the null it was published with and the two lists would disagree about the same
        # goal. Rebuilt here from the list this pass just named, which is the only list it touches.
        B.publish_only_the_goals_that_count(doc.get('rows') or [])
        doc['name_refill'] = {'at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
                              'filled': len(filled), 'rows_touched': rows_touched,
                              'still_unnamed': after['unnamed'],
                              'rule': ('a goal is named only from the map, by the athlete id in its own photo or the '
                                       'exact Latin name on the row; a goal the map cannot name stays unnamed and '
                                       'counted')}
        changed, was, marker = B.write_feed(doc, a.path)
        report['written'] = changed
        report['marker'] = {'was': was, 'now': marker}
    print(json.dumps(report, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == '__main__':
    sys.exit(main())
