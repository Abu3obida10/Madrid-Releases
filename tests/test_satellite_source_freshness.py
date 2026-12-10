"""The satellite file says how old each of its sources is, and says "unknown" when it does not know.

2026-12-10: "الحقل اللي بيتقرا ومحدش بيكتبه أسوأ من حقل مشيل، لأنه بيطمّن ... فيتكتب من
source_freshness بعتبة حقيقية لكل مصدر" · "age_min = (now - fetched_at_utc) بالدقايق، ولو fetched_at_utc بـnull
يبقى age_min بـnull" · "لو مفيش وقت، اكتب unknown صريح، مش null وسايبه".

Measured on the served match_satellite.json at 2026-12-10 02:35Z: `stale_sources: []` while the file itself was
seven hours old, `filgoal` carried `fetched_at_utc 2026-12-05T02:05:35Z` with `age_min: 0`, and `match_channels`
carried `fetched_at_utc: null` beside `rows: 330`. `stale_sources` was read by `build_sources.py:114` and written by
nothing, so the "old sources" line on the sources screen could never appear.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_match_satellite as B  # noqa: E402

NOW = '2026-12-10T02:35:00Z'


class TheAgeIsMeasured(unittest.TestCase):
    def test_a_five_day_old_read_is_not_zero_minutes(self):
        fresh = {'filgoal': {'fetched_at_utc': '2026-12-05T02:05:35Z', 'age_min': 0, 'rows': 147}}
        stale = B.source_ages(fresh, NOW)
        self.assertEqual(fresh['filgoal']['age_min'], 5 * 24 * 60 + 29)
        self.assertEqual(stale, ['filgoal'])

    def test_a_source_read_ten_minutes_ago_is_not_stale(self):
        fresh = {'live-feed': {'fetched_at_utc': '2026-12-10T02:25:00Z'}}
        self.assertEqual(B.source_ages(fresh, NOW), [])
        self.assertEqual(fresh['live-feed']['age_min'], 10)

    def test_a_source_with_no_read_time_says_unknown_and_is_not_judged(self):
        fresh = {'match_channels': {'fetched_at_utc': None, 'age_min': None, 'rows': 330}}
        self.assertEqual(B.source_ages(fresh, NOW), [])
        self.assertEqual(fresh['match_channels']['fetched_at_utc'], 'unknown')
        self.assertIsNone(fresh['match_channels']['age_min'])
        self.assertIsNone(fresh['match_channels']['stale_after_minutes'])

    def test_a_source_whose_cadence_nobody_knows_is_neither_stale_nor_fresh(self):
        fresh = {'mystery': {'fetched_at_utc': '2020-01-01T00:00:00Z'}}
        self.assertEqual(B.source_ages(fresh, NOW), [])
        self.assertIsNone(fresh['mystery']['stale_after_minutes'])

    def test_every_threshold_is_a_number_in_the_code(self):
        self.assertEqual(B.SOURCE_STALE_AFTER_MINUTES['live-feed'], 30)
        self.assertEqual(B.SOURCE_STALE_AFTER_MINUTES['filgoal'], 26 * 60)
        self.assertIsNone(B.SOURCE_STALE_AFTER_MINUTES['match_channels'])

    def test_the_writer_writes_the_field_the_reader_reads(self):
        with open(os.path.join(ROOT, 'scripts', 'build_match_satellite.py'), encoding='utf8') as fh:
            src = fh.read()
        self.assertIn('ms["stale_sources"] = source_ages(', src)
        with open(os.path.join(ROOT, 'scripts', 'build_sources.py'), encoding='utf8') as fh:
            self.assertIn("d.get('stale_sources')", fh.read())


if __name__ == '__main__':
    unittest.main()
