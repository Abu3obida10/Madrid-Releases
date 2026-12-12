import os
import sys
import unittest
from copy import deepcopy

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'scripts'))
import build_league_scorers_ar as scorers


class ScorerDisplayById(unittest.TestCase):
    def test_only_the_decided_365_athlete_spelling_moves(self):
        row = {'player_365_id': 38192, 'player_ar': 'ايفان توني', 'rank': 2, 'value': 3}
        doc = {'competitions': [
            {'scorers': [dict(row, player_ar='إيفان توني')], 'assists': [dict(row, player_365_id='38192')]},
            {'scorers': [dict(row, player_365_id=99), dict(row, player_ar='جاكومو'),
                         dict(row, player_365_id=None, ys_player_id=38192)]},
        ]}
        expected = deepcopy(doc)
        expected['competitions'][0]['assists'][0]['player_ar'] = 'إيفان توني'
        self.assertEqual(scorers.apply_scorer_display_names(doc), 1)
        self.assertEqual(doc, expected)
        self.assertEqual(scorers.apply_scorer_display_names(doc), 0)
