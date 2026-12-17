#!/usr/bin/env python3
"""A fixture whose source moved it must not keep the old time and the old word for ever.

Owner 2026-12-17 (parent 19:39 Cairo): Qamishli x Tishreen (2026-12-17|13:00|ys:81532653|ys:102073) is 24 December
13:00Z at the source and was 17 December in our row. The page's own kickoff was already being read (`start_utc`,
used for the status) and never compared with the row's, and the candidate window is computed from the scheduled
kickoff, so the row left the window at 15:45Z and was never read again - `scheduled` for ever, for a match that
moved a week.
"""
import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import live_job as L

NOW = dt.datetime(2026, 12, 17, 12, 1, tzinfo=dt.timezone.utc)


def row(kickoff='2026-12-17T13:00:00Z'):
    return {'match_key': '2026-12-17|13:00|ys:81532653|ys:102073', 'kickoff_utc': kickoff,
            'home_id': '81532653', 'away_id': '102073', 'status': 'scheduled'}


class TheMoveIsSeen(unittest.TestCase):
    def test_a_week_later_is_a_move_and_its_size_is_reported(self):
        moved = L.kickoff_moved(row(), '2026-12-24T13:00:00Z', NOW)
        self.assertIsNotNone(moved)
        self.assertEqual(moved[0], '2026-12-17T13:00:00Z')
        self.assertEqual(moved[1], '2026-12-24T13:00:00Z')
        self.assertAlmostEqual(moved[2], 168.0, places=1)

    def test_a_few_minutes_is_clock_drift_and_not_a_move(self):
        self.assertIsNone(L.kickoff_moved(row(), '2026-12-17T13:20:00Z', NOW))

    def test_a_page_with_no_start_says_nothing(self):
        self.assertIsNone(L.kickoff_moved(row(), None, NOW))

    def test_a_row_with_no_kickoff_says_nothing(self):
        self.assertIsNone(L.kickoff_moved(row(None), '2026-12-24T13:00:00Z', NOW))

    def test_moving_earlier_is_a_move_too(self):
        moved = L.kickoff_moved(row('2026-12-17T13:00:00Z'), '2026-12-17T10:00:00Z', NOW)
        self.assertIsNotNone(moved)
        self.assertAlmostEqual(moved[2], -3.0, places=1)

    def test_the_postponement_threshold_is_the_one_that_matters(self):
        # a three-hour correction is a correction; a week is a postponement
        self.assertLess(abs(L.kickoff_moved(row(), '2026-12-17T16:00:00Z', NOW)[2]), L.POSTPONED_SHIFT_H)
        self.assertGreaterEqual(abs(L.kickoff_moved(row(), '2026-12-24T13:00:00Z', NOW)[2]), L.POSTPONED_SHIFT_H)


if __name__ == '__main__':
    unittest.main()
