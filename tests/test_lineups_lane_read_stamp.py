"""A failed read carries no read time, and a cached page carries its own.

Owner 2026-12-09 13:53 Cairo (parent): the lane stamped `checked_at` with the build clock whenever the read failed
(`read_at or now`), so the one row whose page never answered held the newest timestamp in the file and every freshness
count read it as fresh. 0030 fixed this in the published builder; this pins the lane's copy of the rule.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
LANE = os.path.join(ROOT, 'scripts', 'lineups_lane')
sys.path.insert(0, LANE)

import read_stamp  # noqa: E402

NOW = '2026-12-09T13:53:00+00:00'


def src(name):
    with open(os.path.join(LANE, name), encoding='utf-8') as f:
        return f.read()


class AReadTimeIsAReadTime(unittest.TestCase):

    def test_a_live_read_keeps_the_time_the_bytes_came_back(self):
        self.assertEqual(read_stamp.stamps({'mode': 'live', 'read_at': 'T1', 'age_s': 0}, NOW), ('T1', None))

    def test_a_cached_read_keeps_the_cache_time_not_the_build_clock(self):
        self.assertEqual(read_stamp.stamps({'mode': 'cache', 'read_at': 'T0', 'age_s': 600}, NOW), ('T0', None))

    def test_a_failed_read_gets_no_read_time_and_keeps_the_attempt(self):
        self.assertEqual(read_stamp.stamps({'mode': 'error', 'read_at': None, 'age_s': 0}, NOW), (None, NOW))

    def test_a_record_with_no_read_time_is_not_stamped_with_now(self):
        self.assertEqual(read_stamp.stamps({'mode': 'live', 'read_at': None}, NOW), (None, NOW))
        self.assertEqual(read_stamp.stamps({}, NOW), (None, NOW))
        self.assertEqual(read_stamp.stamps(None, NOW), (None, NOW))


class TheBuilderUsesTheRule(unittest.TestCase):

    def test_checked_at_no_longer_falls_back_to_the_build_clock(self):
        body = src('build_dataset.py')
        self.assertIn('read_stamp.stamps(', body)
        self.assertNotIn('"checked_at": LAST_FETCH["read_at"] or now.isoformat()', body)

    def test_a_failed_read_says_so_instead_of_not_published(self):
        body = src('build_dataset.py')
        self.assertIn('READ_ERROR_AR', body)
        self.assertIn("READ_ERROR_AR if _checked_at is None", body)


if __name__ == '__main__':
    unittest.main()
