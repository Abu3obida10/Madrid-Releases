#!/usr/bin/env python3
"""A competition label on a head-to-head row must be true for the two clubs on that row.

On غزل المحلة x الأهلي المصري, 9 of the 10 meetings printed «الدوري الإنجليزي
الممتاز», every one of them carried from the previous published file. These assertions pin the three
rules that replaced that: the name map no longer names a competition two countries share unless the clubs
sit in the country the name belongs to; the carry pass refuses a label the clubs contradict and says so
on the row; and a meeting that names only one side is not printed at all.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_match_details_feed as b  # noqa: E402
import build_match_h2h_ar as ar  # noqa: E402

DECLARED = {
    'الدوري الإنجليزي': ('إنجلترا', ('ويلز',)),
    'الدوري الإنجليزي الممتاز': ('إنجلترا', ('ويلز',)),
    'الدوري المصري': ('مصر', ()),
    'الدوري الألماني': ('ألمانيا', ()),
    'الدوري النمساوي': ('النمسا', ()),
}
COUNTRIES = {'101': 'مصر', '102': 'مصر', '201': 'إنجلترا', '202': 'ويلز', '301': 'ألمانيا', '302': 'النمسا'}


class Guard(unittest.TestCase):
    def setUp(self):
        b._H2H_GATE = (DECLARED, COUNTRIES)

    def tearDown(self):
        # the gate is cached per process; dropping the cache is what a fresh process sees, and an empty gate
        # left behind would make every later test read 'unjudged' and print a label it should refuse.
        b.__dict__.pop('_H2H_GATE', None)

    def test_a_label_from_another_country_is_contradicted(self):
        verdict, why = b.h2h_label_verdict('الدوري الإنجليزي الممتاز', '101', '102')
        self.assertEqual(verdict, 'contradicted')
        self.assertIn('مصر', why)

    def test_a_label_that_fits_is_ok(self):
        self.assertEqual(b.h2h_label_verdict('الدوري الإنجليزي الممتاز', '201', '202')[0], 'ok')

    def test_an_unknown_country_is_not_evidence_against(self):
        self.assertEqual(b.h2h_label_verdict('الدوري الإنجليزي الممتاز', '999', '998')[0], 'unjudged')
        self.assertEqual(b.h2h_label_verdict('دوري أبطال أوروبا', '201', '301')[0], 'unjudged')


def _block(rows, state='ok'):
    return {'state': state, 'finished_matches': len(rows), 'matches': rows}


class H2hBlock(unittest.TestCase):
    def setUp(self):
        b._H2H_GATE = (DECLARED, COUNTRIES)

    def tearDown(self):
        # the gate is cached per process; dropping the cache is what a fresh process sees, and an empty gate
        # left behind would make every later test read 'unjudged' and print a label it should refuse.
        b.__dict__.pop('_H2H_GATE', None)

    def _row(self, league_ar, home='101', away='102', home_ar='غزل المحلة', away_ar='الأهلي'):
        return {'utc': '2025-08-25T15:00:00.000Z', 'home_id': home, 'away_id': away,
                'home_ar': home_ar, 'away_ar': away_ar, 'score_home': 0, 'score_away': 0,
                'league_ar': league_ar}

    def test_a_contradicted_label_is_removed_and_the_row_stays(self):
        out = b.h2h_block(_block([self._row('الدوري الإنجليزي الممتاز')]))
        row = out['matches'][0]
        self.assertIsNone(row['competition_ar'])
        self.assertTrue(row['competition_ar_unverified'])
        self.assertEqual(row['competition_ar_absent'], 'label_rejected')
        self.assertEqual(row['competition_ar_rejected']['value'], 'الدوري الإنجليزي الممتاز')
        self.assertEqual((row['home_ar'], row['away_ar']), ('غزل المحلة', 'الأهلي'))

    def test_a_label_that_fits_is_printed(self):
        out = b.h2h_block(_block([self._row('الدوري الإنجليزي الممتاز', '201', '202',
                                            'ستوك سيتي', 'كوينز بارك رينجرز')]))
        self.assertEqual(out['matches'][0]['competition_ar'], 'الدوري الإنجليزي الممتاز')
        self.assertNotIn('competition_ar_unverified', out['matches'][0])

    def test_a_row_with_no_label_says_so(self):
        out = b.h2h_block(_block([self._row(None)]))
        self.assertEqual(out['matches'][0]['competition_ar_absent'], 'no_label_in_source')

    def test_a_meeting_with_no_arabic_name_is_printed_with_the_source_latin_name(self):
        bad = self._row('الدوري المصري')
        bad['away_ar'] = None
        bad['away_name'] = 'Ried'
        out = b.h2h_block(_block([bad]))
        row = out['matches'][0]
        self.assertEqual(len(out['matches']), 1)
        self.assertIsNone(row['away_ar'])
        self.assertEqual(row['away_name'], 'Ried')
        self.assertEqual(row['home_name'], 'غزل المحلة')
        self.assertEqual(row['name_source'], 'source_latin')
        self.assertEqual(row['name_script'], 'latin')
        self.assertEqual(out['shown'], 1)

    def test_a_meeting_named_in_neither_script_is_not_printed(self):
        bad = self._row('الدوري المصري')
        bad['home_ar'] = bad['away_ar'] = None
        out = b.h2h_block(_block([bad]))
        self.assertEqual(out['matches'], [])
        self.assertEqual(out['unreadable_rows'], 1)
        self.assertTrue(out['unreadable_reason'])
        # a number on the screen may not sit above a shorter list without saying so
        self.assertEqual(out['shown'], 0)
        self.assertEqual(out['finished_matches'], 0)
        self.assertEqual(out['finished_matches_source'], 1)


class Carry(unittest.TestCase):
    def setUp(self):
        b._H2H_GATE = (DECLARED, COUNTRIES)

    def tearDown(self):
        # the gate is cached per process; dropping the cache is what a fresh process sees, and an empty gate
        # left behind would make every later test read 'unjudged' and print a label it should refuse.
        b.__dict__.pop('_H2H_GATE', None)

    def _doc(self, key, label=None):
        row = {'utc': '2025-08-25T15:00:00.000Z', 'home_ar': 'غزل المحلة', 'away_ar': 'الأهلي',
               'score_home': 0, 'score_away': 0}
        if label:
            row['competition_ar'] = label
        return {'match_key': key, 'h2h': {'matches': [row]}}

    def test_a_label_the_clubs_contradict_is_not_carried(self):
        doc = self._doc('2026-12-10|18:00|ys:101|ys:102')
        prev = self._doc('2026-12-10|18:00|ys:101|ys:102', 'الدوري الإنجليزي الممتاز')
        self.assertEqual(b.carry_h2h_labels(doc, prev), 0)
        row = doc['h2h']['matches'][0]
        self.assertNotIn('competition_ar', row)
        self.assertTrue(row['carried_unverified'])
        self.assertEqual(row['competition_ar_absent'], 'label_rejected')
        self.assertEqual(doc['h2h_carried_unverified'], 1)

    def test_a_label_that_fits_is_carried(self):
        doc = self._doc('2026-12-05|15:00|ys:201|ys:202')
        prev = self._doc('2026-12-05|15:00|ys:201|ys:202', 'الدوري الإنجليزي الممتاز')
        self.assertEqual(b.carry_h2h_labels(doc, prev), 1)
        row = doc['h2h']['matches'][0]
        self.assertEqual(row['competition_ar'], 'الدوري الإنجليزي الممتاز')
        self.assertTrue(row['competition_ar_carried'])


class NameMap(unittest.TestCase):
    def test_the_shared_names_are_not_in_the_name_only_map(self):
        for name in ('Premier League', 'Bundesliga', 'Serie A', 'Ligue 1', 'FA Cup', 'Super League'):
            self.assertNotIn(name, ar.MAP)
            self.assertIn(name, ar.MAP_BY_COUNTRY)

    def test_a_shared_name_is_written_only_for_the_country_it_names(self):
        declared = ar.load_competition_country()
        countries = ar.load_team_countries()
        eg = {'league_latin': 'Premier League', 'home_id': '101752', 'away_id': '101745',
              'home_ar': 'غزل المحلة', 'away_ar': 'الأهلي المصري'}
        self.assertEqual(ar.name_map_by_country(eg, declared, countries)[0], None)
        en = {'league_latin': 'Premier League', 'home_id': '10252', 'away_id': '9826',
              'home_ar': 'أستون فيلا', 'away_ar': 'كريستال بالاس'}
        self.assertEqual(ar.name_map_by_country(en, declared, countries)[0], 'الدوري الإنجليزي الممتاز')


if __name__ == '__main__':
    unittest.main()
