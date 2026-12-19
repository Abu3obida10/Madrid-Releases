"""A finished row with no score says why its list cannot be counted, instead of saying nothing.

Owner 2026-12-19 (parent 12:43 EET): the served centre carried two finished rows with no goals_state at all -
2026-12-10|17:45|ys:480291|ys:8687 and 2026-12-10|20:00|ys:10039|ys:439132 - because the pass skipped any row whose
score was not an int. `missing` was 2 where the todo says it must be 0.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'scripts'))
import build_match_center as bmc  # noqa: E402


class AFinishedRowWithNoScore(unittest.TestCase):
    def test_it_gets_not_recorded_with_a_reason(self):
        rows = [{'match_key': 'k', 'status': 'finished', 'score_home': None, 'score_away': None}]
        bmc.annotate_goals_state(rows)
        self.assertEqual(rows[0]['goals_state'], 'not_recorded')
        self.assertIn('no_result', rows[0]['absent']['goals'])
        self.assertTrue(rows[0]['goals_withheld']['reason'])

    def test_a_row_that_is_not_finished_is_left_alone(self):
        rows = [{'match_key': 'k', 'status': 'not_started'}]
        bmc.annotate_goals_state(rows)
        self.assertNotIn('goals_state', rows[0])

    def test_a_zero_zero_row_is_still_zero_zero(self):
        rows = [{'match_key': 'k', 'status': 'finished', 'score_home': 0, 'score_away': 0, 'scorers': {}}]
        bmc.annotate_goals_state(rows)
        self.assertEqual(rows[0]['goals_state'], 'zero_zero')


if __name__ == '__main__':
    unittest.main()
