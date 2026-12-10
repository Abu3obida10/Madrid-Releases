"""A form side is found by either of the row's two ids for the club, and the row says which one it used.

The centre records a FotMob id and the team id the fixture carries. The form loop read the first only, so a side
whose FotMob id was never proved was published blank while its team block sat in the tree under the other id -
2026-12-10, AZ x Sturm Graz: `away_fotmob_id` null, `away_team_id` 10014, `team_blocks/10014.json` present with
five rows. Falling back is not enough on its own: a silent fallback is the same defect wearing a different id, so
the row records the identity it used.

These tests call the writer and read the document it produced.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_match_details_feed as B  # noqa: E402

BLOCK = {'form': [{'home': 'Sturm Graz', 'away': 'Rapid', 'result': 'W', 'score': '1 - 0',
                   'date': '2026-11-01', 'tournament': 'Bundesliga', 'match_url': 'u1'}],
         'name_latin': 'Sturm Graz', 'source_url': 'https://www.fotmob.com/teams/10014/x',
         'read_at_utc': '2026-12-09T10:19:58Z'}


class ATwoIdRowUsesBoth(unittest.TestCase):
    def test_the_fotmob_id_is_read_first(self):
        rec = {'away_fotmob_id': '10014', 'away_team_id': '999'}
        tb, field, tid = B.side_team_block(rec, 'away', {'10014': BLOCK, '999': BLOCK})
        self.assertEqual((field, tid), ('away_fotmob_id', '10014'))

    def test_the_team_id_is_used_when_the_fotmob_id_is_absent(self):
        rec = {'away_fotmob_id': None, 'away_team_id': '10014'}
        tb, field, tid = B.side_team_block(rec, 'away', {'10014': BLOCK})
        self.assertIs(tb, BLOCK)
        self.assertEqual((field, tid), ('away_team_id', '10014'))

    def test_a_side_with_no_id_at_all_has_no_block(self):
        self.assertEqual(B.side_team_block({'away_fotmob_id': None}, 'away', {'10014': BLOCK}),
                         (None, None, None))

    def test_the_published_row_says_which_identity_it_used(self):
        doc = {'absent': {}}
        rec = {'away_fotmob_id': None, 'away_team_id': '10014', 'away_ar': 'شتورم غراتس'}
        self.assertTrue(B.set_form_side(doc, rec, 'away', {'10014': BLOCK}))
        self.assertEqual(list((doc.get('form') or {}).keys()), ['away'])
        used = (doc.get('form_identity') or {}).get('away') or {}
        self.assertEqual((used.get('used'), used.get('team_id')), ('away_team_id', '10014'))
        self.assertTrue(used.get('why'), 'an identity chosen without a reason is a silent choice')

    def test_a_side_found_by_its_fotmob_id_records_no_identity(self):
        doc = {'absent': {}}
        rec = {'away_fotmob_id': '10014', 'away_team_id': '999', 'away_ar': 'شتورم غراتس'}
        self.assertTrue(B.set_form_side(doc, rec, 'away', {'10014': BLOCK}))
        self.assertEqual(doc.get('form_identity'), None)


if __name__ == '__main__':
    unittest.main()
