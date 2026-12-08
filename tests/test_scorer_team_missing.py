"""A row with no team says so, and a competition counts how many.

2026-12-08 (main): a scorer row with an empty team and nothing else looks broken on the screen: a player, a number,
and a blank. Part of that was our reader (fixed in build_league_scorers_eg.py). The rest is the source sending no
team - 365scores answers competitorId -1 with isLeftClub true - and the honest answer is a flag, not a guess at his
current club.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import build_competition_tables as B  # noqa: E402


def rec(scorers, assists=None):
    return {'status': 'ok', 'scorers': scorers, 'assists': assists or []}


class T(unittest.TestCase):
    def test_a_row_with_no_team_is_marked_and_counted(self):
        r = rec([{'player_ar': 'أ', 'team_ar': 'الأهلي', 'value': 3},
                 {'player_ar': 'ب', 'team_ar': None, 'value': 2}],
                [{'player_ar': 'ج', 'team_ar': '', 'value': 1}])
        B.mark_missing_teams(r)
        self.assertNotIn('team_missing', r['scorers'][0])
        self.assertTrue(r['scorers'][1]['team_missing'])
        self.assertTrue(r['assists'][0]['team_missing'])
        self.assertEqual(r['teams_missing'], 2)

    def test_a_competition_whose_rows_all_carry_a_team_carries_no_count(self):
        r = rec([{'player_ar': 'أ', 'team_ar': 'الأهلي', 'value': 3}])
        B.mark_missing_teams(r)
        self.assertNotIn('teams_missing', r)
        self.assertNotIn('team_missing', r['scorers'][0])

    def test_a_row_that_later_carries_a_team_loses_the_marker(self):
        r = rec([{'player_ar': 'أ', 'team_ar': 'الأهلي', 'value': 3, 'team_missing': True}])
        B.mark_missing_teams(r)
        self.assertNotIn('team_missing', r['scorers'][0])
        self.assertNotIn('teams_missing', r)

    def test_a_whitespace_team_counts_as_no_team(self):
        r = rec([{'player_ar': 'أ', 'team_ar': '   ', 'value': 3}])
        B.mark_missing_teams(r)
        self.assertTrue(r['scorers'][0]['team_missing'])
        self.assertEqual(r['teams_missing'], 1)


if __name__ == '__main__':
    unittest.main()
