#!/usr/bin/env python3
"""A team the crests map does not carry still gets its Arabic name, by the id the scorers row actually has.

2026-12-13 (parent): fifteen scorer rows on the served file had no team_ar, all in competitions the centre carries,
and none of their fotmob ids was in team_crests.json (823 teams keyed by ys_team_id). data/team_names_fotmob_ar.json
is the join by fotmob_team_id beside that map, and every name in it is the owner's, given by hand.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import scorer_row_names as S  # noqa: E402

MAP = os.path.join(ROOT, 'data', 'team_names_fotmob_ar.json')


class TheFotmobMapCarriesTheNames(unittest.TestCase):
    def test_the_fifteen_ids_are_in_the_map(self):
        teams = json.load(open(MAP, encoding='utf-8'))['teams']
        expected = {'9904': 'هانوفر 96', '8188': 'ماغديبورغ', '6266': 'بينيفينتو', '9889': 'مانتوفا',
                    '9887': 'مودينا', '8545': 'رافينا', '9876': 'هيلاس فيرونا', '8465': 'ألديرشوت تاون',
                    '10222': 'ستافورد رينجرز', '8677': 'بيتربره يونايتد', '45723': 'فليتوود تاون',
                    '265240': 'أوزبكستان تحت 17', '2180469': 'موزمبيق تحت 17', '685305': 'تشيلي تحت 17'}
        for k, v in expected.items():
            self.assertEqual(teams.get(k), v)

    def test_a_row_with_a_fotmob_id_takes_its_name(self):
        teams = json.load(open(MAP, encoding='utf-8'))['teams']
        comps = [{'scorers': [{'fotmob_team_id': 9904, 'team_ar': None}]}]
        S.re_resolve_names(comps, teams)
        self.assertEqual(comps[0]['scorers'][0]['team_ar'], 'هانوفر 96')

    def test_a_row_the_map_does_not_hold_is_left_as_it_was(self):
        teams = json.load(open(MAP, encoding='utf-8'))['teams']
        comps = [{'scorers': [{'fotmob_team_id': 1, 'team_ar': 'اسم موجود'}]}]
        S.re_resolve_names(comps, teams)
        self.assertEqual(comps[0]['scorers'][0]['team_ar'], 'اسم موجود')

    def test_the_build_reads_the_map_beside_the_crests_map(self):
        src = open(os.path.join(ROOT, 'scripts', 'build_league_scorers.py'), encoding='utf-8').read()
        self.assertIn('team_names_fotmob_ar.json', src)
        self.assertIn('tn.setdefault(str(_tid), _name)', src)


if __name__ == '__main__':
    unittest.main()
