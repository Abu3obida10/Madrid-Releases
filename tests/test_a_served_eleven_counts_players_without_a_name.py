"""The lineup lane counts the players it serves without a name, every cycle.

Owner 2026-12-12 (parent): the number is counted and printed, not enforced by a write guard - a guard on a state
that does not occur today reassures without watching anything. Measured on the published tree at `aa52ffa9`:
`lineups/` 390 documents, 16,458 player rows, 16,188 with `name_ar`, 0 with no name at all.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts', 'lineups_lane'))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import prove_sorted as P  # noqa: E402


def doc(*players):
    return {'fixtures': [{'match_key': 'k', 'home': {'starters': list(players)}, 'away': {'starters': []}}]}


class PlayersWithoutAName(unittest.TestCase):
    def test_a_named_row_is_not_counted(self):
        n, nameless = P.players_without_a_name(doc({'name_ar': 'محمد صلاح', 'name_latin': 'Mohamed Salah'}))
        self.assertEqual((n, nameless), (1, 0))

    def test_a_latin_only_row_has_a_name(self):
        # a Latin spelling is a name the screen can print; counting it as nameless would report 270 rows as a
        # defect they are not
        n, nameless = P.players_without_a_name(doc({'name_ar': None, 'name_latin': 'Brad Potts'}))
        self.assertEqual((n, nameless), (1, 0))

    def test_a_row_with_neither_is_counted(self):
        n, nameless = P.players_without_a_name(doc({'name_ar': None, 'name_latin': None},
                                                   {'name_ar': '  ', 'name_latin': ''}))
        self.assertEqual((n, nameless), (2, 2))

    def test_the_bench_is_counted_too(self):
        d = {'fixtures': [{'match_key': 'k',
                           'home': {'starters': [{'name_ar': 'أ'}], 'bench': [{'name_ar': None}]},
                           'away': {'starters': [], 'bench': []}}]}
        self.assertEqual(P.players_without_a_name(d), (2, 1))

    def test_a_per_match_file_with_home_and_away_at_the_root_is_counted(self):
        # the shape every file under lineups/ uses; the display-order reader does not read it and is not widened
        d = {'match_key': 'k', 'home': {'starters': [{'name_ar': 'أ'}, {'name_latin': 'X'}]},
             'away': {'starters': [{'name_ar': None}]}}
        self.assertEqual(P.players_without_a_name(d), (3, 1))

    def test_a_document_with_no_sides_counts_nothing(self):
        self.assertEqual(P.players_without_a_name({'fixtures': []}), (0, 0))


if __name__ == '__main__':
    unittest.main()
