"""The served-file guard names the three states the owner asked for, and only where the numbers earn them.

Owner 2026-12-19 (parent morning list #4): file_refused_lane_running, lane_stopped, file_stale - measured from
git log, with a lane-to-files map, and git log as the fallback when the commits API 403s.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'scripts'))
import guard_the_served_file_is_the_one_in_the_repo as g  # noqa: E402


class TheThreeStates(unittest.TestCase):
    def test_four_writes_missed_is_a_stopped_lane(self):
        self.assertEqual(g.state_of({'verdict': 'red', 'writes_missed': 4.5}), 'lane_stopped')

    def test_one_write_missed_is_stale_not_stopped(self):
        self.assertEqual(g.state_of({'verdict': 'red', 'writes_missed': 1.2}), 'file_stale')

    def test_a_lane_that_ran_and_left_the_stamp_is_a_refusal(self):
        self.assertEqual(g.state_of({'verdict': 'red', 'writes_missed': 1.2}, lane_ran=True),
                         'file_refused_lane_running')

    def test_a_lane_that_ran_but_the_file_is_current_is_not_a_refusal(self):
        self.assertEqual(g.state_of({'verdict': 'green'}, lane_ran=True), 'file_current')

    def test_a_row_that_could_not_be_measured_says_so(self):
        self.assertEqual(g.state_of({'verdict': 'not_measured'}), 'not_measured')

    def test_the_lane_map_names_the_lane_for_match_channels(self):
        self.assertIn('refresh-channels-30', g.LANE_FOR_FILE['match_channels.json'])


if __name__ == '__main__':
    unittest.main()
