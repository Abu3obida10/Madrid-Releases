"""A sheet from a source that carries no Arabic still names where the Arabic it prints came from.

Owner 2026-12-13 (parent 11:24): refresh-lineups refused to push for ten runs because
`test_a_latin_sheet_gets_its_arabic_by_id` found 436 rows whose `name_ar_source` was "missing" while the screen
would print an Arabic name. The test is right: the value was there and the evidence was not. A shard written by a
source that carries no Arabic (ESPN writes `name_ar_source: missing`) can reach expected_lineups.json with an Arabic
name filled in afterwards from `player_names_ar.json`, and that map records the source of every spelling it holds.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import backfill_confirmed_lineups as B  # noqa: E402
import player_names_rule as names_guard  # noqa: E402

ALLOWED = {'365scores', 'curated', 'latin'}


def player(latin, ar, source='missing'):
    return {'player_id': 1, 'name_latin': latin, 'name_ar': ar, 'name_ar_source': source,
            'shirt_number': 1, 'position': 'GK', 'x': 0.1, 'y': 0.5, 'photo': None}


class TheRowNamesThePath(unittest.TestCase):
    def test_an_arabic_name_the_map_holds_carries_the_maps_source(self):
        rec, _how = names_guard.load().resolve('Mostafa Shobeir')
        self.assertTrue(rec, 'the map must hold this name for the test to mean anything')
        row = B.player_row(player('Mostafa Shobeir', rec['ar']))
        self.assertEqual(row['name_ar'], rec['ar'])
        self.assertEqual(row['name_ar_source'], rec.get('source') or 'curated')
        self.assertIn(row['name_ar_source'], ALLOWED)

    def test_a_name_the_map_does_not_hold_is_never_relabelled_on_a_guess(self):
        row = B.player_row(player('Nobody Atall', 'اسم مخترع'))
        self.assertEqual(row['name_ar_source'], 'missing')

    def test_an_arabic_name_the_map_spells_differently_is_not_relabelled(self):
        rec, _how = names_guard.load().resolve('Mostafa Shobeir')
        self.assertTrue(rec)
        row = B.player_row(player('Mostafa Shobeir', 'اسم تاني خالص'))
        self.assertEqual(row['name_ar_source'], 'missing')

    def test_a_row_with_no_arabic_name_still_says_missing(self):
        row = B.player_row(player('Mostafa Shobeir', None))
        self.assertIsNone(row['name_ar'])
        self.assertEqual(row['name_ar_source'], 'missing')

    def test_a_row_that_already_names_its_source_is_left_alone(self):
        row = B.player_row(player('Mostafa Shobeir', 'مصطفى شوبير', source='365scores'))
        self.assertEqual(row['name_ar_source'], '365scores')


if __name__ == '__main__':
    unittest.main()
