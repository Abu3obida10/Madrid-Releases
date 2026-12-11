#!/usr/bin/env python3
"""One threshold for "fresh", in the two places that decide whether a referee is published.

The centre flagged `referee_ar_stale_reading` when the read was older than the build (`age > 0`) while the same file
calls a referee, commentator and stadium value fresh for `VALUE_FRESH_HOURS` (24). The details build refused anything
not read on the match's own calendar day. Measured 2026-12-12: 241 rows carried the flag and 81 of them had a read
under 24 hours old; Preston x Middlesbrough had a referee read five hours before kickoff withheld as `stale_read`
because the clock had crossed midnight.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_match_details_feed as F  # noqa: E402
import build_match_center as C  # noqa: E402


class TheLayerReadIsFreshWithinTheSameDayBound(unittest.TestCase):
    def test_a_read_five_hours_before_kickoff_across_midnight_is_fresh(self):
        row = {'fetched_at': '2026-12-11T20:31:51Z'}
        self.assertTrue(F.layer_read_is_from_the_match_day(row, '2026-12-12|12:30|ys:8411|ys:8549'))

    def test_a_read_older_than_the_bound_is_not_fresh(self):
        row = {'fetched_at': '2026-12-10T09:00:00Z'}
        self.assertFalse(F.layer_read_is_from_the_match_day(row, '2026-12-12|12:30|ys:8411|ys:8549'))

    def test_a_row_with_no_read_time_is_not_fresh(self):
        self.assertFalse(F.layer_read_is_from_the_match_day({}, '2026-12-12|12:30|ys:8411|ys:8549'))

    def test_a_key_with_no_kickoff_is_not_fresh(self):
        self.assertFalse(F.layer_read_is_from_the_match_day({'fetched_at': '2026-12-11T20:31:51Z'}, '2026-12-12'))


class TheCentreUsesTheSameNumber(unittest.TestCase):
    def test_the_flag_is_the_files_own_freshness_rule(self):
        self.assertEqual(C.VALUE_FRESH_HOURS, 24)
        self.assertEqual(F.LAYER_READ_FRESH_HOURS, C.VALUE_FRESH_HOURS)

    def test_a_five_hour_old_read_is_not_stale(self):
        doc = {'matches': [{'referee_ar': 'ماثيو كورليت',
                            'referee_ar_provenance': {'read_at_utc': '2026-12-11T20:31:51Z'}}]}
        fresh, stale, no_read = C.settle_referee_reading(doc, stamp='2026-12-12T01:25:00Z')
        self.assertEqual(stale, 0)
        self.assertEqual(fresh, 1)
        self.assertFalse(doc['matches'][0]['referee_ar_stale_reading'])

    def test_a_read_older_than_the_bound_is_stale(self):
        doc = {'matches': [{'referee_ar': 'زيد ثامر',
                            'referee_ar_provenance': {'read_at_utc': '2026-12-08T10:00:00Z'}}]}
        fresh, stale, no_read = C.settle_referee_reading(doc, stamp='2026-12-12T01:25:00Z')
        self.assertEqual(stale, 1)
        self.assertTrue(doc['matches'][0]['referee_ar_stale_reading'])


if __name__ == '__main__':
    unittest.main()
