"""A kickoff whose status-implied start disagrees is marked, and the published time is never moved.

2026-12-10: on the served centre one row carried kickoff_disagreement_minutes -13.6 (2026-12-09|19:00|ys:8370|
ys:8315) while its own match page prints 2026-12-09T19:00:00+00:00. The published kickoff was right and the implied
value was the outlier, so the row needs to say which one disagreed - not to have the two averaged or the time moved.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_match_center as C  # noqa: E402


def row(kickoff='2026-12-09T19:00:00Z'):
    return {'kickoff_utc': kickoff, 'status': 'not_started'}


class TheSignIsRecorded(unittest.TestCase):
    def test_a_late_implied_start_is_positive(self):
        rec = row()
        C.apply_live(rec, {}, {'status': 'LIVE', 'minute': 45, 'minute_at': '2026-12-09T20:13:36Z'})
        self.assertEqual('positive', rec['kickoff_implied_sign'])
        self.assertNotIn('kickoff_implied_note', rec)

    def test_an_early_implied_start_is_negative_and_says_so(self):
        rec = row()
        C.apply_live(rec, {}, {'status': 'LIVE', 'minute': 60, 'minute_at': '2026-12-09T20:13:36Z'})
        self.assertLess(rec['kickoff_disagreement_minutes'], 0)
        self.assertEqual('negative', rec['kickoff_implied_sign'])
        self.assertIn('unchanged', rec['kickoff_implied_note'])

    def test_the_published_kickoff_is_never_moved(self):
        rec = row()
        C.apply_live(rec, {}, {'status': 'LIVE', 'minute': 60, 'minute_at': '2026-12-09T20:13:36Z'})
        self.assertEqual('2026-12-09T19:00:00Z', rec['kickoff_utc'])

    def test_no_tick_means_no_sign(self):
        rec = row()
        C.apply_live(rec, {}, {})
        self.assertNotIn('kickoff_implied_sign', rec)


if __name__ == '__main__':
    unittest.main()
