#!/usr/bin/env python3
"""One cancellation is one entry, however many times the build runs.

2026-12-19 (parent 05:28): goals_cancelled_without_a_goal went 85 -> 90 -> 94 on one row. Measured on the centre at
03:14:55Z: row 2026-12-17|20:00|ys:8524|ys:8127 carrying 94 entries with one and the same seen_at
(2026-12-17T21:56:53.305Z). The line appended without asking whether the event was already on the row, and the row
is carried forward between builds, so a single cancellation grew by one per build.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_match_center as B


class ACancelledGoalIsNotAppendedTwice(unittest.TestCase):
    def _tick(self):
        return {'vars': [{'sub_type_id': 25, 'label': 'الهدف الغي', 'team': 'away', 'minute': 77,
                          'first_seen_utc': '2026-12-17T21:56:53.305Z'}]}

    def test_the_same_event_lands_once(self):
        rec = {'scorers': {'home': [], 'away': []}}
        B.type_the_cancelled_goals(rec, self._tick())
        B.type_the_cancelled_goals(rec, self._tick())
        B.type_the_cancelled_goals(rec, self._tick())
        self.assertEqual(len(rec['goals_cancelled_without_a_goal']), 1)

    def test_a_different_event_still_lands(self):
        rec = {'scorers': {'home': [], 'away': []}}
        B.type_the_cancelled_goals(rec, self._tick())
        other = {'vars': [{'sub_type_id': 25, 'label': 'الهدف الغي', 'team': 'away', 'minute': 83,
                           'first_seen_utc': '2026-12-17T22:10:00.000Z'}]}
        B.type_the_cancelled_goals(rec, other)
        self.assertEqual(len(rec['goals_cancelled_without_a_goal']), 2)


if __name__ == '__main__':
    unittest.main()
