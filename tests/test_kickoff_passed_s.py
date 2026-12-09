"""A row whose time passed with no result says so in a number, and no new status value is invented.

Measured on the served match_center.json of 2026-12-09: 7 rows had a kickoff behind the clock and still read as
upcoming (5 of them status null, none of them ever going to get a result), and on match_live.json 20 rows. The
file's status values are the five the app already understands, so the fact is published beside the status instead.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_match_center as C
import live_job as L

NOW = '2026-12-09T14:22:36Z'


class TheNumberItself(unittest.TestCase):
    def test_a_past_kickoff_is_a_positive_count_of_seconds(self):
        self.assertEqual(C._kickoff_passed_s('2026-12-09T11:00:00Z', NOW), 3 * 3600 + 22 * 60 + 36)
        self.assertEqual(L.kickoff_passed_s('2026-12-09T11:00:00Z', L.parse_iso(NOW)), 3 * 3600 + 22 * 60 + 36)

    def test_a_future_kickoff_is_null_not_zero(self):
        self.assertIsNone(C._kickoff_passed_s('2026-12-09T18:00:00Z', NOW))
        self.assertIsNone(L.kickoff_passed_s('2026-12-09T18:00:00Z', L.parse_iso(NOW)))

    def test_a_missing_or_unreadable_kickoff_is_null(self):
        for bad in (None, '', 'not a time'):
            self.assertIsNone(C._kickoff_passed_s(bad, NOW))
            self.assertIsNone(L.kickoff_passed_s(bad, L.parse_iso(NOW)))


class TheFilesCarryIt(unittest.TestCase):
    def setUp(self):
        self.centre = open(os.path.join(ROOT, 'scripts', 'build_match_center.py'), encoding='utf-8').read()
        self.live = open(os.path.join(ROOT, 'scripts', 'live_job.py'), encoding='utf-8').read()

    def test_every_centre_row_is_stamped(self):
        self.assertIn("rec['kickoff_passed_s'] = _kickoff_passed_s(rec.get('kickoff_utc'), _stamp_now)", self.centre)

    def test_every_live_row_is_stamped_including_the_carried_ones(self):
        i = self.live.index("_r['kickoff_passed_s'] = kickoff_passed_s(")
        out = self.live.index("out = dict(\n        block='match_live'")
        self.assertLess(i, out)

    def test_the_ticking_field_does_not_count_as_a_content_change(self):
        self.assertIn('save_feed(lp, out, content=content_without_ages)', self.live)
        self.assertIn('if k != \'kickoff_passed_s\'', self.centre)
        self.assertIn('def content_without_ages(doc):', self.live)

    def test_the_tick_rows_do_not_carry_the_age(self):
        self.assertIn("if k != 'kickoff_passed_s'} for r in out['rows']", self.live)


if __name__ == '__main__':
    unittest.main()
