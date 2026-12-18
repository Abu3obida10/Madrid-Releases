#!/usr/bin/env python3
"""A row whose goal list does not add up to its score must say so on itself - counted on the published centre.

Owner 2026-12-18 (parent 02:15 Cairo): "صف فيه سكور وأهداف مش متسقة من غير علامة = عدّاد بيفشل."

Measured on the served centre (match_center.json, generated_utc 2026-12-18T00:03:32Z): 35 of the 435 rows that carry
goals had a score their counting goals did not reach, and `goals_mismatch` existed on 0 rows. A list may legitimately
be short - a partial read, a page that names two of five - but a reader must not have to subtract two numbers to find
out, and a counter cannot count what nothing marks.

The build marks every one of them (build_match_center.mark_the_goal_lists_that_do_not_add_up) after the cancelled
goals are typed. This reads the file it wrote: a green build is not a statement about the file.

Exit 0 when every mismatching row carries the mark; 1 when any does not, naming the first five rows.
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CENTRE = os.path.join(ROOT, 'match_center.json')
NOT_A_GOAL = ('disallowed', 'penalty_missed')


def counting_goals(rec):
    scorers = (rec or {}).get('scorers') or {}
    return {side: len([e for e in (scorers.get(side) or [])
                       if isinstance(e, dict) and str(e.get('type') or 'goal') not in NOT_A_GOAL])
            for side in ('home', 'away')}


def unmarked(doc):
    """[match_key] for every row whose counting goals do not reach its score and that carries no mark."""
    out = []
    for rec in (doc or {}).get('matches') or []:
        if not isinstance(rec, dict):
            continue
        score = rec.get('score') or {}
        home, away = score.get('home'), score.get('away')
        if home is None or away is None:
            continue
        scorers = rec.get('scorers') or {}
        if not (scorers.get('home') or scorers.get('away')):
            continue
        counted = counting_goals(rec)
        if (counted['home'], counted['away']) == (home, away):
            continue
        if isinstance(rec.get('goals_mismatch'), dict):
            continue
        out.append(rec.get('match_key'))
    return out


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    path = argv[0] if argv else CENTRE
    try:
        with open(path, encoding='utf-8') as fh:
            doc = json.load(fh)
    except (OSError, ValueError) as e:
        print('::error::goal list guard: %s could not be read (%r) - a file that cannot be checked is not a pass'
              % (path, e))
        return 1
    rows = len((doc or {}).get('matches') or [])
    marked = sum(1 for r in (doc or {}).get('matches') or []
                 if isinstance(r, dict) and isinstance(r.get('goals_mismatch'), dict))
    bad = unmarked(doc)
    print('goal lists: %d row(s) of %d marked goals_mismatch · %d unmarked mismatch(es)'
          % (marked, rows, len(bad)))
    if not bad:
        return 0
    print('  first %s' % ', '.join(str(k) for k in bad[:5]))
    print('::error::goal list guard: %d row(s) carry a score their goals do not reach with no mark - the build marks '
          'them in mark_the_goal_lists_that_do_not_add_up' % len(bad))
    return 1


if __name__ == '__main__':
    sys.exit(main())
