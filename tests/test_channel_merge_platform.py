"""The platform invariant on match_channels broadcasts.

Owner 2026-12-07: the previous check counted platform nulls and refused any growth over a baseline recorded by
an older run. Once six rows were added without a platform, that baseline went stale and every run was refused
forever, so the served file stopped updating while each run reported a healthy refusal.

The replacement: a row may be added without a platform, a platform the file already carries may not be lost, and
the counts must close. These tests hold all three.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))

import channel_merge as cm


def rows(*platforms):
    return [{'match_key': '2026-12-07|20:00|a|b',
             'broadcasts': [{'channel': 'ch%d' % i, 'platform': p} for i, p in enumerate(platforms)]}]


class PlatformInvariantTest(unittest.TestCase):

    def test_the_counts_split_entries_into_value_and_null(self):
        self.assertEqual(cm.platform_counts(rows('beIN', None, 'Shasha')), (3, 2, 1))

    def test_an_added_row_with_no_platform_does_not_trip_the_guard(self):
        entries, value, null = cm.platform_counts(rows(*['beIN'] * 216 + [None]))
        self.assertEqual((entries, value, null), (217, 216, 1))
        self.assertIsNone(cm.platform_refusal(entries, value, null))

    def test_a_lost_value_trips_it_even_when_the_arithmetic_closes(self):
        entries, value, null = cm.platform_counts(rows(*['beIN'] * 215 + [None]))
        msg = cm.platform_refusal(entries, value, null)
        self.assertIsNotNone(msg)
        self.assertIn('215', msg)
        self.assertIn('216', msg)

    def test_counts_that_do_not_close_trip_it(self):
        msg = cm.platform_refusal(10, 5, 4)
        self.assertIsNotNone(msg)
        self.assertIn('does not close', msg)

    def test_a_file_above_the_floor_passes(self):
        self.assertIsNone(cm.platform_refusal(400, 300, 100))

    def test_the_floor_is_the_value_the_published_file_carries(self):
        self.assertEqual(cm.PLATFORM_VALUE_FLOOR, 216)


if __name__ == '__main__':
    unittest.main()
