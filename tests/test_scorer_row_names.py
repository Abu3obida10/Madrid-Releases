"""A carried-forward row is re-derived, not copied.

Measured on the served league_scorers.json before this existed: 59 of 677 rows had an empty team_ar, and 20 of
those had a fotmob team id that team_crests.json already carried a name for. The name was there, the row was
empty, because the carry-forward loop copies an unreached competition as published and only competition_ar was
re-derived afterwards.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

from scorer_row_names import re_resolve_names


def a_competition(scorers=None, assists=None):
    return {'fotmob_league_id': 47, 'scorers': scorers or [], 'assists': assists or []}


class ACarriedRowIsReDerived(unittest.TestCase):
    def test_a_name_the_map_knows_is_written_onto_a_row_that_had_none(self):
        comp = a_competition(scorers=[{'player_en': 'Cyriel Dessers', 'fotmob_team_id': 10200, 'team_ar': None}])
        re_resolve_names([comp], {'10200': 'باناثينايكوس'})
        self.assertEqual(comp['scorers'][0]['team_ar'], 'باناثينايكوس')

    def test_the_assists_rows_are_walked_too(self):
        comp = a_competition(assists=[{'player_en': 'X', 'fotmob_team_id': 7753, 'team_ar': None}])
        re_resolve_names([comp], {'7753': 'أوفي كريت'})
        self.assertEqual(comp['assists'][0]['team_ar'], 'أوفي كريت')

    def test_a_team_the_map_does_not_know_keeps_the_name_it_had(self):
        comp = a_competition(scorers=[{'fotmob_team_id': 6033, 'team_ar': 'اسم قديم'}])
        re_resolve_names([comp], {'10200': 'باناثينايكوس'})
        self.assertEqual(comp['scorers'][0]['team_ar'], 'اسم قديم',
                         'a missing team is a coverage gap in the crests file, not a reason to lose a name')

    def test_a_row_with_no_team_id_is_left_alone(self):
        row = {'player_en': 'X', 'team_ar': None}
        comp = a_competition(scorers=[row])
        re_resolve_names([comp], {'10200': 'باناثينايكوس'})
        self.assertEqual(comp['scorers'][0], row)

    def test_a_map_that_gains_a_team_fills_the_row_it_left_empty_last_time(self):
        # the regression this exists for: run once with an empty map, then again once the team is published
        comp = a_competition(scorers=[{'fotmob_team_id': 165228, 'team_ar': None}])
        re_resolve_names([comp], {})
        self.assertIsNone(comp['scorers'][0]['team_ar'])
        re_resolve_names([comp], {'165228': 'جوهور دار التعظيم'})
        self.assertEqual(comp['scorers'][0]['team_ar'], 'جوهور دار التعظيم')


if __name__ == '__main__':
    unittest.main()
