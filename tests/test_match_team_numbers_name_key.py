"""A fixture side and a standings row are the same club when the names are one name.

2026-12-10: `match_team_numbers.json` matched a side to a table row with a fold that keeps the spaces, so
«لو مان» never met the table's «لومان» and the row was found through the curated alias map instead, and
«بودو/جليمت» through the fuzzy matcher. Over the 1398 sides that have a table, 4 change and all 4 are the
same row found by name: 0 sides gain a table row, 0 lose one.

The similarity step keeps the spaced form on purpose - measured, folding it too dropped «سيلتا فيجو» from
a match it finds today and added «سيسكا - صوفيا» to one it does not.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

ROWS = [(0, {'name_ar': 'لومان', 'rank': 7}),
        (0, {'name_ar': 'سيلتا فيجو', 'rank': 9}),
        (0, {'name_ar': 'بودو جليمت', 'rank': 1}),
        (0, {'name_ar': 'الزمالك', 'rank': 3})]


class TheSameClubIsTheSameName(unittest.TestCase):

    def test_a_space_that_moved_is_the_same_club(self):
        import build_match_team_numbers as T
        self.assertTrue(T.same_club_name('لو مان', 'لومان'))
        self.assertTrue(T.same_club_name('بودو/جليمت', 'بودو جليمت'))

    def test_two_clubs_are_two_names(self):
        import build_match_team_numbers as T
        self.assertFalse(T.same_club_name('الأهلي', 'الزمالك'))
        self.assertFalse(T.same_club_name('', ''))
        self.assertFalse(T.same_club_name(None, 'لومان'))

    def test_the_row_is_found_by_name_not_by_the_alias_map(self):
        import build_match_team_numbers as T
        ti, r, how = T.resolve('لو مان', 'الدوري الفرنسي', ROWS, {}, '6379', {})
        self.assertEqual((how, r['name_ar'], ti), ('name', 'لومان', 0))

    def test_a_letter_that_really_differs_still_goes_to_the_matcher(self):
        import build_match_team_numbers as T
        # غ and ج are two letters: not one name, so the row is reached by similarity, and it is reached
        ti, r, how = T.resolve('سيلتا فيغو', 'الدوري الإسباني', ROWS, {}, None, {})
        self.assertEqual((how, r['name_ar']), ('similar', 'سيلتا فيجو'))

    def test_a_curated_alias_is_still_used_when_the_names_are_different(self):
        import build_match_team_numbers as T
        aliases = T.alias_index({'clubs': [{'canonical': 'لومان', 'aliases': ['كانو'], 'competitions': None}]})
        ti, r, how = T.resolve('كانو', 'الدوري الفرنسي', ROWS, {}, None, aliases)
        self.assertEqual((how, r['name_ar']), ('alias', 'لومان'))

    def test_an_id_match_still_wins_over_every_name(self):
        import build_match_team_numbers as T
        rows = [(0, {'name_ar': 'لومان', 'source_competitor_id': 11}),
                (0, {'name_ar': 'كانو', 'source_competitor_id': 12})]
        ti, r, how = T.resolve('كانو', 'الدوري الفرنسي', rows, {'6379': '11'}, '6379', {})
        self.assertEqual((how, r['name_ar']), ('id', 'لومان'))


if __name__ == '__main__':
    unittest.main()
