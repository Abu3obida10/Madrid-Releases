"""A list that kept its length while named players left is churn, and the gate has to say so before it refuses.

Pipeline parent 2026-12-11: `competition_scorers.json` was refused twelve times in five and a half hours. The build
it refused was 348 values larger than the file it protected; the refusal came from the Arabic-name census dropping
by three in one list whose length had not changed, and the churn exception written for exactly that case - its own
docstring says counting it as thinning is what froze the file - never ran, because `lost_rows` refused first. These
tests hold the decision apart: churn is weighed before the refusal, a shorter list still refuses, and a row that
keeps its place and loses its Arabic name still refuses.
"""
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'scripts'))

import build_competition_tables as B  # noqa: E402


def row(name_ar, name_en, pid=None, rank=1, team=None):
    r = {'player_en': name_en, 'rank': rank}
    if name_ar:
        r['player_ar'] = name_ar
    if pid:
        r['player_id'] = pid
        r['team'] = team or 'A club'
    return r


def doc(rows, assists=None):
    return {'competitions': {'comp': {'status': 'ok', 'scorers': rows, 'assists': assists or []}}}


NAMED = [row('أحمد', 'Ahmed', 11), row('باسم', 'Basem', 12), row('تامر', 'Tamer', 13),
         row('حسام', 'Hossam', 14), row('رامي', 'Rami', 15)]


class ChurnIsWeighedBeforeTheRefusal(unittest.TestCase):
    def test_a_list_that_kept_its_length_is_not_a_thinning_when_the_named_rows_were_replaced(self):
        old = doc(NAMED)
        new = doc(NAMED[2:] + [row(None, 'Weidmann'), row(None, 'I. Gruda')])
        allowed, changed, pairs = B.churn_leaves(new, old)
        self.assertEqual(pairs, {('comp', 'scorers')}, 'the list kept five rows and changed members')
        self.assertEqual(B.lost_rows(old, new), ['ARABIC comp / scorers: 5 -> 3'],
                         'without the churn set the census reads as a loss')
        self.assertEqual(B.lost_rows(old, new, pairs), [],
                         'with it, the two names left with the two rows that left')
        self.assertGreaterEqual(B.nonnull(new) + allowed, B.nonnull(old),
                                'the build grew: the arithmetic the gate uses must accept it')

    def test_the_departing_names_are_recorded_and_not_lost_silently(self):
        old = doc(NAMED)
        new = doc(NAMED[2:] + [row(None, 'Weidmann'), row(None, 'I. Gruda')])
        B.record_list_churn(new, old)
        change = new['competitions']['comp']['list_churn']['scorers']
        self.assertEqual([e.get('name') for e in change['out']], ['أحمد', 'باسم'],
                         'a build allowed to lose two named players must say which two')
        self.assertEqual(len(change['in']), 2)


class ARealLossIsStillRefused(unittest.TestCase):
    def test_a_list_that_got_shorter_refuses_even_when_the_churn_set_names_it(self):
        old = doc(NAMED)
        new = doc(NAMED[2:])
        self.assertIn('ROWS comp / scorers: 5 -> 3', B.lost_rows(old, new, {('comp', 'scorers')}),
                      'the churn set can excuse a name, never a row')

    def test_a_row_that_keeps_its_place_and_loses_its_arabic_name_is_not_churn(self):
        old = doc(NAMED)
        nameless = dict(NAMED[0])
        del nameless['player_ar']
        new = doc([nameless] + NAMED[1:])
        allowed, changed, pairs = B.churn_leaves(new, old)
        self.assertEqual(pairs, set(), 'the same player_id kept its place, so nobody left the list')
        self.assertEqual(B.lost_rows(old, new, pairs), ['ARABIC comp / scorers: 5 -> 4'],
                         'a row that stays and goes nameless is a loss, not churn')


class TheRecordedCountIsDataNotABookkeepingLedger(unittest.TestCase):
    def test_the_builders_own_record_is_kept_out_of_the_undeclared_count(self):
        paths = ['competitions/comp/list_churn/scorers/rows',
                 'competitions/comp/list_churn/scorers/out/#0/name',
                 'competitions/comp/list_churn/at',
                 'competitions/comp/carried_from',
                 'competitions/comp/alias_of',
                 'competitions/comp/note',
                 'competitions/comp/scorers/player_ar=أحمد/player_ar']
        self.assertEqual(B.data_leaves_only(paths), ['competitions/comp/scorers/player_ar=أحمد/player_ar'],
                         '39 of the 42 recorded leaves were this ledger; a count that includes them is unreadable')

    def test_a_data_leaf_that_is_not_a_ledger_is_kept(self):
        paths = ['competitions/comp/scorers/rows', 'competitions/comp/assists/player_ar=سامي/player_ar']
        self.assertEqual(B.data_leaves_only(paths), paths)


if __name__ == '__main__':
    unittest.main()


class AChurnedRowTakesItsNameOutOfTheCount(unittest.TestCase):
    def test_a_departing_players_arabic_name_is_churn_and_not_an_undeclared_leaf(self):
        old = doc(NAMED)
        new = doc(NAMED[2:] + [row(None, 'Weidmann'), row(None, 'I. Gruda')])
        pairs = B.churn_leaves(new, old)[2]
        leaves = ['competitions/comp/scorers/player_ar=أحمد/player_ar',
                  'competitions/comp/scorers/player_ar=باسم/player_ar']
        self.assertEqual(B.data_leaves_only(leaves, pairs, old), [],
                         'both rows left the list, so both names left with them')

    def test_a_row_that_stayed_and_lost_its_name_is_still_counted(self):
        old = doc(NAMED)
        nameless = dict(NAMED[0])
        del nameless['player_ar']
        new = doc([nameless] + NAMED[1:])
        pairs = B.churn_leaves(new, old)[2]
        leaves = ['competitions/comp/scorers/player_ar=أحمد/player_ar']
        self.assertEqual(B.data_leaves_only(leaves, pairs, old), leaves,
                         'this row is still in the list: nothing left, so nothing is excused')
