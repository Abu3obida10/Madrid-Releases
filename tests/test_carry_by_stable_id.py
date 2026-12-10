"""The previous row is found by the source's own id, not by the name it rewrote.

2026-12-10: build_match_table looked the previous row up by its Arabic name. When 365scores rewrote a word
(نيوكاسل -> نيوكاسل يونايتد) the lookup missed, three rows lost ys_team_id, crest and their home/away split, and
the published file went 8451 -> 8438 non-null values. The build refused to write - correctly - and the lane stood
still for five hours. The row already carried `source_competitor_id`, which does not move when a name does.
"""
import importlib.util
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import prev_row as pr


def prev_rows():
    return [
        {'rank': 12, 'name_ar': 'نيوكاسل', 'source_competitor_id': '4471',
         'ys_team_id': '10261', 'crest': 'https://imgs.ysscores.com/teams/150/3721690119405.png',
         'home_points': 9, 'home_won': 2, 'away_points': 7},
        {'rank': 17, 'name_ar': 'منتخب السويس', 'source_competitor_id': '8812',
         'ys_team_id': '103017', 'crest': None, 'home_points': 4},
        {'rank': 8, 'name_ar': 'سبورتنج لشبونة', 'source_competitor_id': None,
         'ys_team_id': '9768', 'crest': None, 'home_points': 11},
    ]


FIELDS = ('ys_team_id', 'crest', 'home_points', 'home_won', 'away_points')


class TheIdDecides(unittest.TestCase):

    def test_a_rewritten_name_keeps_the_row_through_the_id(self):
        row = {'rank': 12, 'name_ar': 'نيوكاسل يونايتد', 'source_competitor_id': '4471', 'ys_team_id': None}
        out, basis = pr.carry(row, prev_rows(), FIELDS)
        self.assertEqual(basis, 'source_competitor_id')
        self.assertEqual(out['ys_team_id'], '10261')
        self.assertEqual(out['home_points'], 9)
        self.assertEqual(out['home_won'], 2)
        self.assertTrue(out['crest'].endswith('.png'))
        self.assertNotIn('carry_missing', out)
        self.assertNotIn('carry_basis', out, 'the basis is returned, not written on the row')

    def test_the_id_wins_over_a_name_that_matches_a_different_row(self):
        # the new row carries the id of the first previous row but the name of nothing: the id still decides
        row = {'rank': 12, 'name_ar': 'اسم جديد تمامًا', 'source_competitor_id': '4471', 'ys_team_id': None}
        out, basis = pr.carry(row, prev_rows(), FIELDS)
        self.assertEqual(basis, 'source_competitor_id')
        self.assertEqual(out['ys_team_id'], '10261')

    def test_without_an_id_the_folded_name_still_carries(self):
        # same word, different marks: the fold answers it
        row = {'rank': 8, 'name_ar': 'سبورتنج لشبونه', 'source_competitor_id': None, 'ys_team_id': None}
        out, basis = pr.carry(row, prev_rows(), FIELDS)
        self.assertEqual(basis, 'name_ar')
        self.assertEqual(out['ys_team_id'], '9768')
        self.assertEqual(out['home_points'], 11)

    def test_no_id_and_no_name_says_it_lost_the_carry(self):
        row = {'rank': 3, 'name_ar': 'فريق مش موجود', 'source_competitor_id': '999999', 'ys_team_id': None}
        out, basis = pr.carry(row, prev_rows(), FIELDS)
        self.assertIsNone(basis)
        self.assertIn('carry_missing', out)
        self.assertIsNone(out['ys_team_id'])
        self.assertNotIn('carry_basis', out)

    def test_a_previous_value_that_is_null_does_not_overwrite_a_read_one(self):
        row = {'rank': 17, 'name_ar': 'منتخب السويس', 'source_competitor_id': '8812', 'ys_team_id': None,
               'crest': 'https://imgs.ysscores.com/teams/fresh.png', 'home_points': 5}
        out, _ = pr.carry(row, prev_rows(), FIELDS)
        self.assertEqual(out['ys_team_id'], '103017')
        self.assertEqual(out['crest'], 'https://imgs.ysscores.com/teams/fresh.png')


    def test_two_rows_answering_to_one_name_are_a_question_not_a_match(self):
        # الأهلي and الاهلي fold to the same key; picking the first would copy one club's values onto another
        rows = [
            {'rank': 1, 'name_ar': 'الأهلي', 'source_competitor_id': None, 'ys_team_id': '111', 'home_points': 9},
            {'rank': 2, 'name_ar': 'الاهلي', 'source_competitor_id': None, 'ys_team_id': '222', 'home_points': 3},
        ]
        row = {'rank': 5, 'name_ar': 'الاهلى', 'source_competitor_id': None, 'ys_team_id': None}
        out, basis = pr.carry(row, rows, FIELDS)
        self.assertEqual(basis, 'ambiguous')
        self.assertIn('carry_ambiguous', out)
        self.assertIsNone(out['ys_team_id'], 'no value may be carried from a row that cannot be told apart')
        self.assertNotIn('carry_missing', out)

    def test_the_id_settles_a_name_that_two_rows_share(self):
        rows = [
            {'rank': 1, 'name_ar': 'الأهلي', 'source_competitor_id': '11', 'ys_team_id': '111'},
            {'rank': 2, 'name_ar': 'الاهلي', 'source_competitor_id': '22', 'ys_team_id': '222'},
        ]
        row = {'rank': 2, 'name_ar': 'الاهلي', 'source_competitor_id': '22', 'ys_team_id': None}
        out, basis = pr.carry(row, rows, FIELDS)
        self.assertEqual(basis, 'source_competitor_id')
        self.assertEqual(out['ys_team_id'], '222')
        self.assertNotIn('carry_ambiguous', out)

    def test_two_rows_sharing_an_id_are_ambiguous_too(self):
        rows = [
            {'rank': 1, 'name_ar': 'أ', 'source_competitor_id': '9', 'ys_team_id': '111'},
            {'rank': 2, 'name_ar': 'ب', 'source_competitor_id': '9', 'ys_team_id': '222'},
        ]
        out, basis = pr.carry({'rank': 1, 'name_ar': 'أ', 'source_competitor_id': '9', 'ys_team_id': None}, rows, FIELDS)
        self.assertEqual(basis, 'ambiguous')
        self.assertIn('carry_ambiguous', out)

    def test_the_builder_uses_this_one_lookup(self):
        spec = importlib.util.spec_from_file_location(
            'bmt', os.path.join(ROOT, 'scripts', 'build_match_table.py'))
        bmt = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(bmt)
        self.assertIs(bmt.prev_row.carry, pr.carry)
        # the id is the key, never a carried value: it comes from the source row itself
        self.assertNotIn('source_competitor_id', bmt.CARRY_FIELDS)
        self.assertIn('ys_team_id', bmt.CARRY_FIELDS)
        self.assertIn('home_points', bmt.CARRY_FIELDS)
        with open(os.path.join(ROOT, 'scripts', 'build_match_table.py'), encoding='utf-8') as fh:
            self.assertIn('carry_ambiguous', fh.read(),
                          'an ambiguous carry must be counted and printed, not only refused')


if __name__ == '__main__':
    unittest.main()
