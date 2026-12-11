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

    def test_the_reader_computes_the_ages_instead_of_reading_the_block(self):
        # 2026-12-11 (parent): "delete the dependence on match_satellite.source_freshness entirely, or leave it for
        # display only and stop deriving alarms from it." This test used to pin the opposite - that build_sources.py
        # read `d.get('stale_sources')`, a field written by a builder no lane runs - and that is exactly how the
        # sources screen ended up showing ages as of the last build of a dead builder. It pins the rule that replaced
        # it: the reader computes the ages itself, at render time.
        with open(os.path.join(ROOT, 'scripts', 'build_match_satellite.py'), encoding='utf8') as fh:
            self.assertIn('ms["stale_sources"] = source_ages(', fh.read())
        with open(os.path.join(ROOT, 'scripts', 'build_sources.py'), encoding='utf8') as fh:
            src = fh.read()
        self.assertIn('source_ages(now)', src)
        self.assertNotIn("d.get('stale_sources')", src)




class TheFilgoalAgeComesFromThePageReader(unittest.TestCase):
    """A stamp nothing writes aged forever while the source was being read every day.

    Measured 2026-12-11: `source_freshness.filgoal` read 2026-12-05T02:05:35Z (8,504 minutes against a 1,560 minute
    threshold) while data/filgoal_match_pages.json held 574 page records, the newest `last_attempt_at`
    2026-12-11T08:23:02Z and 98 of them that same day. The alarm was real in form and false in substance.
    """

    def test_the_newest_page_read_wins(self):
        doc = {'matches': {'a': {'last_attempt_at': '2026-12-10T13:32:04Z'},
                           'b': {'last_attempt_at': '2026-12-11T08:23:02Z'},
                           'c': {'error': 'blocked', 'tried': True}}}
        self.assertEqual(B.newest_page_read(doc), '2026-12-11T08:23:02Z')

    def test_no_page_reads_is_not_a_stamp(self):
        self.assertIsNone(B.newest_page_read(None))
        self.assertIsNone(B.newest_page_read({}))
        self.assertIsNone(B.newest_page_read({'matches': {'a': {'last_attempt_at': None}}}))

    def test_the_block_is_written_from_the_pages_file_before_the_ages_are_computed(self):
        src = open(os.path.join(ROOT, 'scripts', 'build_match_satellite.py'), encoding='utf-8').read()
        self.assertIn('filgoal_match_pages.json', src)
        self.assertIn('newest_page_read(_fg_pages)', src)
        self.assertLess(src.index('_fg_newest'), src.index('ms["stale_sources"] = source_ages('),
                        'the age is computed from the block, so the block has to be set first')

if __name__ == '__main__':
    unittest.main()
