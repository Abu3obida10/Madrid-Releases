"""A value is late when a read point passed after it was read, not when it turned 24 hours old.

2026-12-12 (parent): the centre judged every printed value against a fixed 24-hour window. Measured on the served
file, the shortest gap between a name appearing and kickoff was 1.9 hours and the median 46.4 - so no single
window can say whether a read is old. The lane reads a fixture when it comes inside a 7-day horizon and then at
T-48h, T-6h and T-1h; a value read after the last point that has passed is current, and one read before it is late.

The same measurement on the 42 rows the old rule called `stale`: 10 had a read point pass over them and 32 were
false alarms.
"""
import os
import sys
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_match_center as B

NOW = '2026-12-12T16:25:40Z'


class TheReadPointsDecide(unittest.TestCase):
    def test_a_fixture_before_its_first_point_has_no_point(self):
        self.assertIsNone(B.latest_read_point('2026-12-20T19:00:00Z', NOW))

    def test_the_latest_passed_point_is_the_one_that_counts(self):
        # kickoff 2026-12-13T19:00Z: points at T-168h (12-06 19:00) and T-48h (12-11 19:00) have passed.
        self.assertEqual(B.latest_read_point('2026-12-13T19:00:00Z', NOW), '2026-12-11T19:00:00Z')

    def test_a_read_before_the_point_is_stale_and_a_read_after_it_is_fresh(self):
        rows = [{'match_key': 'a', 'commentator_ar': 'س', 'kickoff_utc': '2026-12-13T19:00:00Z',
                 'commentator_provenance': {'read_at_utc': '2026-12-11T15:36:19Z'}},
                {'match_key': 'b', 'commentator_ar': 'ص', 'kickoff_utc': '2026-12-13T19:00:00Z',
                 'commentator_provenance': {'read_at_utc': '2026-12-12T12:00:00Z'}}]
        B.attach_value_ages(rows, NOW)
        self.assertEqual(rows[0]['values']['commentator']['value_state'], 'stale')
        self.assertEqual(rows[1]['values']['commentator']['value_state'], 'fresh')


class OnePlatformOneName(unittest.TestCase):
    def test_every_spelling_of_one_app_lands_on_one_arabic_name(self):
        for variant in ('ستارزبلاي', 'StarzPlay', 'stc tv / StarzPlay', 'Starz Play Sports 1'):
            self.assertEqual(B.PLATFORM_AR.get(B.platform_key(variant)), 'ستارزبلاي', variant)
        for variant in ('إم بي سي شاهد رياضة', 'MBC شاهد | رياضة', 'MBC شاهد'):
            self.assertEqual(B.PLATFORM_AR.get(B.platform_key(variant)), 'شاهد', variant)

    def test_a_platform_not_in_the_map_keeps_its_own_spelling(self):
        # guessing an Arabic name is worse than a Latin one: a wrong Arabic name reads as a fact.
        self.assertIsNone(B.PLATFORM_AR.get(B.platform_key('SS Sport')))
        self.assertIsNone(B.PLATFORM_AR.get(B.platform_key('بي إن سبورت 1')))


if __name__ == '__main__':
    unittest.main()
