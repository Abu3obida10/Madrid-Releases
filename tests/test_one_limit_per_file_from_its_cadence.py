#!/usr/bin/env python3
"""One limit per file, computed from the cadence of the lane that writes it.

Owner 2026-12-16 (parent 12:43 Cairo): `match_channels.json` was allowed 6 hours by
`assert_content_age.DEFAULT_MANIFEST` and 3 hours by `channels_age_guard.MAX_HOURS`, while the lane that
writes it runs every 30 minutes. Two numbers for one file is the same defect as three periods for one
decision, and 6 hours is twelve missed cycles reported as fresh.

The rule these tests pin: the number comes from `lane_cadence`, both readers ask the same place, and every
verdict the freshness guard publishes says which limit it was measured against.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import assert_content_age as age  # noqa: E402
import channels_age_guard as guard  # noqa: E402
import lane_cadence  # noqa: E402


def manifest_limit(path):
    for entry in age.DEFAULT_MANIFEST:
        if entry['file'] == path:
            return entry['max_age_h']
    raise AssertionError('%s is not in the manifest' % path)


class OneLimitFromTheCadence(unittest.TestCase):
    def test_the_limit_is_the_lane_s_cadence(self):
        self.assertEqual(1.0, lane_cadence.limit_h('refresh-channels-30'))
        self.assertEqual(3.0, lane_cadence.limit_h('refresh-channels-frequencies', 3))

    def test_match_channels_is_an_hour_in_the_manifest(self):
        self.assertEqual(1.0, manifest_limit('match_channels.json'),
                         'the lane runs every 30 minutes: an hour is two missed cycles')

    def test_the_guard_outside_the_lane_reads_the_same_number(self):
        self.assertEqual(manifest_limit('match_channels.json'), guard.MAX_HOURS,
                         'two limits for one file is the defect this module closes')

    def test_the_registry_keeps_three_cycles_of_its_hourly_lane(self):
        self.assertEqual(lane_cadence.limit_h('refresh-channels-frequencies', 3),
                         manifest_limit('channels_frequencies.json'))

    def test_a_verdict_says_which_limit_it_was_measured_against(self):
        ok, _line, rec = age.check({'file': 'match_channels.json', 'key': 'last_read_at',
                                    'max_age_h': 1.0, 'schema': None},
                                   age.parse_stamp('2026-12-16T10:00:00Z'))
        self.assertTrue(ok)
        self.assertEqual(1.0, rec.get('input_limit_h'), 'a record without its limit cannot be read by a person')

    def test_a_lane_nobody_wrote_down_is_not_guessed(self):
        with self.assertRaises(KeyError):
            lane_cadence.limit_h('a-lane-that-does-not-exist')


if __name__ == '__main__':
    unittest.main()
