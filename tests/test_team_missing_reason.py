"""A row with no team carries words, not just a flag.

Six scorer rows publish an empty team with only `team_missing: true`. A boolean is
not a sentence, and a screen drawing the row has nothing to show. The reason is a short Arabic one; the club is not
filled, because 365 answers competitorId -1 with isLeftClub for a player who has left the club he scored for, and a
guessed club is worse than none.
"""
import os, sys, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_competition_tables as B


class AMissingTeamIsExplained(unittest.TestCase):
    def test_a_row_with_no_team_gets_a_flag_and_a_sentence(self):
        rec = {'scorers': [{'player_ar': 'player', 'team_ar': ''}]}
        B.mark_missing_teams(rec)
        self.assertTrue(rec['scorers'][0]['team_missing'])
        self.assertEqual(rec['scorers'][0]['team_missing_ar'], 'النادي مش معروف')
        self.assertEqual(rec['teams_missing'], 1)

    def test_the_club_is_never_invented(self):
        rec = {'scorers': [{'player_ar': 'player', 'team_ar': ''}]}
        B.mark_missing_teams(rec)
        self.assertFalse(str(rec['scorers'][0].get('team_ar') or '').strip())

    def test_a_row_with_a_team_carries_no_missing_marker(self):
        rec = {'scorers': [{'player_ar': 'player', 'team_ar': 'team', 'team_missing': True,
                            'team_missing_ar': 'x'}]}
        B.mark_missing_teams(rec)
        self.assertNotIn('team_missing', rec['scorers'][0])
        self.assertNotIn('teams_missing', rec)


if __name__ == '__main__':
    unittest.main()
