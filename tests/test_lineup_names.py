"""An Arabic name travels to the shard only when the corpus carries it twice, and always marked unverified.

Owner 2026-12-08 (parent): a name that lives in one served document disappears with that document's next rebuild, and
nobody notices until it is gone from the screen. Filling it at build time makes it repeatable - but only from
witnesses: the same club, the same exact Latin name, in two documents. One witness is a coincidence, two names are not
a fact, and neither is written.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_lineups_day as D  # noqa: E402
import lineup_names as N  # noqa: E402


def side(team_id, players, latin_team=None):
    return {'team_id': team_id, 'team_name_latin': latin_team,
            'starters': [{'name_latin': l, 'name_ar': a} for l, a in players]}


def doc(home, away):
    return {'match_key': 'k', 'home': home, 'away': away}


class Witnesses(unittest.TestCase):
    def test_two_documents_are_enough_and_one_is_not(self):
        d1 = doc(side(10, [('Makan Sacko', 'ماكان ساكو'), ('Other Guy', 'أخرى')]), side(20, []))
        d2 = doc(side(10, [('Makan Sacko', 'ماكان ساكو')]), side(20, []))
        idx = N.index([d1, d2])
        target = side(10, [('Makan Sacko', None), ('Other Guy', None)])
        filled = N.fill(target, idx)
        self.assertEqual(1, filled)
        self.assertEqual('ماكان ساكو', target['starters'][0]['name_ar'])
        self.assertIs(False, target['starters'][0]['name_ar_verified'])
        self.assertEqual(N.SOURCE, target['starters'][0]['name_ar_source'])
        self.assertIsNone(target['starters'][1]['name_ar'])   # one witness only

    def test_two_names_with_equal_standing_are_not_a_fact(self):
        d1 = doc(side(10, [('S. Ndiaye', 'س. انديای')]), side(20, []))
        d2 = doc(side(10, [('S. Ndiaye', 'س. نداي')]), side(20, []))
        target = side(10, [('S. Ndiaye', None)])
        self.assertEqual(0, N.fill(target, N.index([d1, d2])))
        self.assertIsNone(target['starters'][0]['name_ar'])

    def test_a_name_already_present_is_left_alone(self):
        d1 = doc(side(10, [('A', 'أ')]), side(20, []))
        d2 = doc(side(10, [('A', 'أ')]), side(20, []))
        target = side(10, [('A', 'اسم تاني')])
        self.assertEqual(0, N.fill(target, N.index([d1, d2])))
        self.assertEqual('اسم تاني', target['starters'][0]['name_ar'])

    def test_a_witness_from_another_club_does_not_count(self):
        d1 = doc(side(10, [('Same Name', 'اسم')]), side(20, []))
        d2 = doc(side(30, [('Same Name', 'اسم')]), side(20, []))
        target = side(10, [('Same Name', None)])
        self.assertEqual(0, N.fill(target, N.index([d1, d2])))

    def test_a_side_without_a_club_id_falls_back_to_its_name(self):
        d1 = doc(side(None, [('A', 'أ')], 'Mali U17'), side(20, []))
        d2 = doc(side(None, [('A', 'أ')], 'Mali U17'), side(20, []))
        target = side(None, [('A', None)], 'Mali U17')
        self.assertEqual(1, N.fill(target, N.index([d1, d2])))


class Wiring(unittest.TestCase):
    def test_the_day_shard_writer_fills_from_the_corpus(self):
        d1 = doc(side(10, [('Makan Sacko', 'ماكان ساكو')]), side(20, []))
        d2 = doc(side(10, [('Makan Sacko', 'ماكان ساكو')]), side(20, []))
        idx = N.index([d1, d2])
        out = D.slim_side(side(10, [('Makan Sacko', None)]), photos=False, names=idx)
        self.assertEqual('ماكان ساكو', out['starters'][0]['name_ar'])
        self.assertIs(False, out['starters'][0]['name_ar_verified'])


if __name__ == '__main__':
    unittest.main()
