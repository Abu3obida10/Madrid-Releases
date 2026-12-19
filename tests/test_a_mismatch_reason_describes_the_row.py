"""The reason on a goals_mismatch row describes that row, or says unrecorded.

Owner 2026-12-19 (parent morning list #3): all 40 marked rows on origin/main carried one identical sentence -
"a cancelled goal is typed disallowed rather than removed" - and 0 of the 40 carried a disallowed row. A reason
that names a cause the row does not hold is a guess wearing a measurement's clothes.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'scripts'))
import build_match_center as bmc  # noqa: E402


def _row(score, home_goals, away_goals, disallowed=0):
    scorers = {'home': [{'minute': 10 + i, 'type': 'goal'} for i in range(home_goals)],
               'away': [{'minute': 20 + i, 'type': 'goal'} for i in range(away_goals)]}
    scorers['away'].extend({'minute': 90 + i, 'type': 'disallowed'} for i in range(disallowed))
    return {'match_key': 'k', 'score': {'home': score[0], 'away': score[1]}, 'scorers': scorers}


class TheReasonNamesWhatTheRowHolds(unittest.TestCase):
    def test_a_row_with_no_disallowed_goal_says_unrecorded_not_disallowed(self):
        rows = [_row((5, 4), 4, 4)]
        bmc.mark_the_goal_lists_that_do_not_add_up(rows)
        gm = rows[0]['goals_mismatch']
        self.assertEqual(gm['cause'], 'unrecorded')
        self.assertEqual(gm['disallowed_on_the_row'], 0)
        self.assertIn('unrecorded', gm['why'])
        self.assertNotIn('typed disallowed rather than removed', gm['why'])

    def test_the_reason_carries_the_numbers_the_row_carries(self):
        rows = [_row((5, 4), 4, 4)]
        bmc.mark_the_goal_lists_that_do_not_add_up(rows)
        why = rows[0]['goals_mismatch']['why']
        self.assertIn('4 and 4', why)
        self.assertIn('5 and 4', why)

    def test_a_row_that_really_holds_a_disallowed_goal_names_it(self):
        rows = [_row((5, 4), 4, 4, disallowed=1)]
        bmc.mark_the_goal_lists_that_do_not_add_up(rows)
        gm = rows[0]['goals_mismatch']
        self.assertEqual(gm['cause'], 'disallowed_goal')
        self.assertEqual(gm['disallowed_on_the_row'], 1)
        self.assertIn('1 goal(s) on this row are typed', gm['why'])

    def test_a_row_that_adds_up_is_not_marked(self):
        rows = [_row((4, 4), 4, 4)]
        bmc.mark_the_goal_lists_that_do_not_add_up(rows)
        self.assertNotIn('goals_mismatch', rows[0])


if __name__ == '__main__':
    unittest.main()
