"""A conflict is settled by a fresh read from the source, never by a comparison, and a rounding is not a conflict.

Owner 2026-12-09 (parent 11:16): «إشارة الشك ما تتمسحش بمقارنة، تتمسح بقراية جديدة من المصدر». Three states, not two:
`verified` when the two sources now print the same number, `near` when they differ by no more than the tolerance for
that kind of field, `conflict` when they differ by more. A page that will not load is `unread`, which is not a
conflict either.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'scripts'))
import reread_stat_conflicts as R  # noqa: E402


class TheToleranceBelongsToTheField(unittest.TestCase):
    def test_a_percentage_tolerates_one_point(self):
        self.assertEqual(R.tolerance_for('possession'), 1)
        self.assertEqual(R.tolerance_for('pass_accuracy'), 1)
        self.assertEqual(R.tolerance_for('anything_pct'), 1)

    def test_a_count_tolerates_one_unit(self):
        for f in ('shots', 'yellow_cards', 'offsides', 'keeper_saves', 'shots_on_target', 'red_cards'):
            self.assertEqual(R.tolerance_for(f), 1, f)

    def test_an_unknown_field_tolerates_nothing(self):
        self.assertEqual(R.tolerance_for('xg'), 0)
        self.assertEqual(R.tolerance_for(''), 0)
        self.assertEqual(R.tolerance_for(None), 0)


class TheThreeStates(unittest.TestCase):
    def test_equal_numbers_are_verified(self):
        self.assertEqual(R.classify(('60', '40'), ('60 %', '40 %'), 'possession'), 'verified')

    def test_one_point_apart_is_near(self):
        self.assertEqual(R.classify(('60', '40'), ('61 %', '39 %'), 'possession'), 'near')
        self.assertEqual(R.classify(('26', '6'), ('25', '6'), 'shots_on_target'), 'near')

    def test_more_than_the_tolerance_stays_a_conflict(self):
        self.assertEqual(R.classify(('16', '20'), ('7', '7'), 'shots'), 'conflict')

    def test_one_side_far_apart_is_a_conflict_even_when_the_other_agrees(self):
        # reading only the home side called this settled; both sides decide
        self.assertEqual(R.classify(('13', '17'), ('13', '19'), 'shots'), 'conflict')

    def test_shots_and_shots_off_target_never_settle(self):
        for field in ('shots', 'shots_off_target'):
            self.assertEqual(R.classify((7, 7), (7, 7), field), 'conflict')
            self.assertEqual(R.classify((7, 7), (8, 7), field), 'conflict')
            self.assertEqual(R.classify((16, 20), (7, 7), field), 'conflict')
        self.assertEqual(R.classify((7, 7), (8, 7), 'shots_on_target'), 'near')

    def test_a_value_that_is_not_a_number_is_a_conflict(self):
        self.assertEqual(R.classify(('n/a', '1'), ('1', '1'), 'shots'), 'conflict')


class WhatTheWriteDoesAndDoesNotTouch(unittest.TestCase):
    def _doc(self):
        return {'matches': [{'match_key': 'm1', 'stats': [
            {'key': 'possession', 'status': 'conflict', 'home': 60, 'away': 40},
            {'key': 'shots', 'status': 'conflict', 'home': 16, 'away': 20},
        ]}]}

    def test_a_settled_row_takes_its_state_and_the_reason(self):
        doc = self._doc()
        moved = {'verified': [{'match_key': 'm1', 'stat': 'possession', 'was': [60, 40],
                               'fotmob': ['60', '40'], 'ysscores': ['60 %', '40 %'], 'tolerance': 1}],
                 'near': [], 'conflict': [], 'unread': []}
        self.assertEqual(R.apply_states(doc, moved, now='2026-12-09T11:20:00Z'), 1)
        row = doc['matches'][0]['stats'][0]
        self.assertEqual(row['status'], 'verified')
        self.assertEqual(row['reread']['at'], '2026-12-09T11:20:00Z')
        self.assertIn('same number', row['reread']['why'])

    def test_a_row_that_stays_a_conflict_is_not_touched(self):
        doc = self._doc()
        moved = {'verified': [], 'near': [], 'conflict': [{'match_key': 'm1', 'stat': 'shots'}], 'unread': []}
        R.apply_states(doc, moved, now='2026-12-09T11:20:00Z')
        row = doc['matches'][0]['stats'][1]
        self.assertEqual(row, {'key': 'shots', 'status': 'conflict', 'home': 16, 'away': 20})

    def test_a_near_row_says_why_it_is_not_a_conflict(self):
        doc = self._doc()
        moved = {'verified': [], 'near': [{'match_key': 'm1', 'stat': 'possession', 'was': [60, 40],
                                           'fotmob': ['60', '40'], 'ysscores': ['61 %', '39 %'], 'tolerance': 1}],
                 'conflict': [], 'unread': []}
        R.apply_states(doc, moved, now='2026-12-09T11:20:00Z')
        row = doc['matches'][0]['stats'][0]
        self.assertEqual(row['status'], 'near')
        self.assertIn('rounding', row['reread']['why'])


class APageThatWillNotLoadIsNotAConflict(unittest.TestCase):
    def test_an_unreadable_page_lands_in_unread(self):
        doc = {'matches': [{'match_key': 'm1', 'stats': [
            {'key': 'shots', 'status': 'conflict',
             'sources': [{'source': 'FotMob', 'url': 'https://x/1'}, {'source': 'YSscores', 'url': 'https://y/1'}]}]}]}
        moved = R.reread(doc, fetch=lambda url: (None, 'http 429'), sleep=0)
        self.assertEqual(moved['unread'][0]['stat'], 'shots')
        self.assertEqual(moved['conflict'], [])


if __name__ == '__main__':
    unittest.main()
