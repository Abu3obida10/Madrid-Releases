"""A points column that does not add up is published as the source gave it, and says it is unexplained.

Owner 2026-12-09 (parent): «الوداد 5W 2D 1L = 14» was published with points_deduction 3 and points_deduction_flag
false - a number this build computed and a flag that said there was no problem. Neither is true: the source says 14
and does not claim a deduction, so the row keeps 14 and says the gap is unexplained. A deduction the source does
flag keeps its number.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import build_competition_tables as B  # noqa: E402


class PointsStayAsTheSourceSaidThem(unittest.TestCase):

    def test_an_unflagged_shortfall_is_not_named_a_deduction(self):
        got = B._deduction({'gamesWon': 5, 'gamesEven': 2, 'points': 14})
        self.assertTrue(got.get('points_unexplained'))
        self.assertEqual(got.get('points_unexplained_gap'), 3)
        self.assertNotIn('points_deduction', got)
        self.assertNotIn('points_deduction_flag', got)
        self.assertIn('14', got['points_unexplained_note'])

    def test_a_flagged_deduction_keeps_its_number(self):
        got = B._deduction({'gamesWon': 8, 'gamesEven': 7, 'points': 27, 'hasPointsDeduction': True})
        self.assertEqual(got['points_deduction'], 4)
        self.assertTrue(got['points_deduction_flag'])
        self.assertNotIn('points_unexplained', got)

    def test_a_row_that_adds_up_carries_nothing(self):
        self.assertEqual(B._deduction({'gamesWon': 5, 'gamesEven': 2, 'points': 17}), {})


class GoalsThatDoNotBalanceSayWhy(unittest.TestCase):

    def tables(self):
        east = [{'goals_for': 60, 'goals_against': 58} for _ in range(1)]
        west = [{'goals_for': 58, 'goals_against': 60} for _ in range(1)]
        return [{'name_ar': 'شرق', 'rows': east}, {'name_ar': 'غرب', 'rows': west}]

    def test_a_group_boundary_is_explained_with_both_numbers(self):
        tables = B._annotate_goals(self.tables())
        for t in tables:
            note = t.get('goals_unbalanced')
            self.assertIsNotNone(note)
            self.assertTrue(note['balances_across_tables'])
            self.assertEqual(note['all_tables_goals_for'], 118)
            self.assertEqual(note['all_tables_goals_against'], 118)
            self.assertIn('118/118', note['why'])

    def test_a_table_that_balances_carries_no_note(self):
        tables = B._annotate_goals([{'name_ar': 'دوري', 'rows': [{'goals_for': 5, 'goals_against': 5}]}])
        self.assertNotIn('goals_unbalanced', tables[0])

    def test_a_whole_competition_that_does_not_balance_says_so(self):
        tables = B._annotate_goals([{'name_ar': 'دوري', 'rows': [{'goals_for': 5, 'goals_against': 4}]}])
        note = tables[0]['goals_unbalanced']
        self.assertFalse(note['balances_across_tables'])
        self.assertIn('source disagreement', note['why'])


if __name__ == '__main__':
    unittest.main()
