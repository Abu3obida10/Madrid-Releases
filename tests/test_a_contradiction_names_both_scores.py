#!/usr/bin/env python3
"""A row marked contradicted says which two scores disagree, and who said the other one.

Measured 2026-12-18T21:07:50Z: row 2026-12-18|13:00|ys:550433|ys:1787233 carried score_source_state contradicted,
score_verification 1-5 read at 20:01:52Z, and score_unproven.reason "the score on this row names no page it was
read from" - a sentence about a missing page on a row that names one and disagrees with it.
"""

import unittest
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_match_center as b


class AContradictionNamesBothScores(unittest.TestCase):
    def test_it(self):
        def row(state, **kw):
            rec = {'match_key': 'k', 'score_home': 0, 'score_away': 1,
                   'score': {'home': 0, 'away': 1}, 'score_source_state': state}
            rec.update(kw)
            return rec

        r = row('contradicted', score_verification={'source': '365 webws', 'source_url': 'https://x/4789396',
                                                    'read_at_utc': '2026-12-18T20:01:52Z', 'agrees': False,
                                                    'home': 1, 'away': 5})
        b.mark_an_unverified_score_in_the_centre([r])
        un = r.get('score_unproven') or {}
        reason = str(un.get('reason') or '')
        self.assertEqual(un.get('state'), 'contradicted')
        for token in ('0-1', '1-5', 'https://x/4789396', '2026-12-18T20:01:52Z'):
            self.assertIn(token, reason)
        self.assertNotIn('names no page', reason)
        by = un.get('by') or {}
        self.assertEqual((by.get('home'), by.get('away')), (1, 5))

        r2 = row('unverified')
        b.mark_an_unverified_score_in_the_centre([r2])
        self.assertIn('names no page', str((r2.get('score_unproven') or {}).get('reason')))
