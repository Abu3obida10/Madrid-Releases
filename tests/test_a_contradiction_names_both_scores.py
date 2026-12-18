#!/usr/bin/env python3
"""A row marked `contradicted` says which two scores disagree, and who said the other one.

Measured 2026-12-18T21:07:50Z on the served centre: 2026-12-18|13:00|ys:550433|ys:1787233 carried
score_source_state `contradicted`, score_verification 1-5 read at 20:01:52Z, and score_unproven.reason
"the score on this row names no page it was read from, so it is published as unproven" - a sentence about a
missing page on a row that names one and disagrees with it.
Run: python3 tests/test_a_contradiction_names_both_scores.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_match_center as b  # noqa: E402


def row(state, **kw):
    rec = {'match_key': 'k', 'score_home': 0, 'score_away': 1,
           'score': {'home': 0, 'away': 1}, 'score_source_state': state}
    rec.update(kw)
    return rec


def main():
    fails = []

    r = row('contradicted', score_verification={'source': '365 webws', 'source_url': 'https://x/4789396',
                                                'read_at_utc': '2026-12-18T20:01:52Z', 'agrees': False,
                                                'home': 1, 'away': 5})
    b.mark_an_unverified_score_in_the_centre([r])
    un = r.get('score_unproven') or {}
    reason = str(un.get('reason') or '')
    if un.get('state') != 'contradicted':
        fails.append('the state is %r, not contradicted' % (un.get('state'),))
    for token in ('0-1', '1-5', 'https://x/4789396', '2026-12-18T20:01:52Z'):
        if token not in reason:
            fails.append('the reason does not name %r: %r' % (token, reason))
    if 'names no page' in reason:
        fails.append('a contradicted row still carries the no-page sentence: %r' % (reason,))
    by = un.get('by') or {}
    if by.get('home') != 1 or by.get('away') != 5:
        fails.append('the other source\'s numbers are not on the row: %r' % (by,))

    r2 = row('unverified')
    b.mark_an_unverified_score_in_the_centre([r2])
    if 'names no page' not in str((r2.get('score_unproven') or {}).get('reason')):
        fails.append('an unverified row lost its own sentence')

    if fails:
        for f in fails:
            print('FAIL ' + f)
        return 1
    print('OK a contradiction names both scores and the page that said the other one')
    return 0


if __name__ == '__main__':
    sys.exit(main())
