#!/usr/bin/env python3
"""A carried star block asks the name map again on the document that ships.

Measured 2026-12-11 on the documents written that hour: 1,267 star rows published `name_ar_absent: not_published`
while `player_names_ar.json` held their Arabic under the exact same Latin string. The block was a carried copy of a
team-block read taken before the map learned the name, and nothing asked again - so the screen showed Latin for a
player whose Arabic this tree already had. The sweep reports how many rows it asked, because a sweep that reaches no
row and says "fine" is the fault this test exists to prevent.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_match_details_feed as b  # noqa: E402

MAP = ({'James Tarkowski': {'ar': 'جيمس تاركوفسكي', 'source_url': 'https://example.invalid/t'}},
       {'james tarkowski': {'ar': 'جيمس تاركوفسكي', 'source_url': 'https://example.invalid/t'}}, {})


def doc_with(rows):
    return {'players': {'home': {'stars': rows}, 'away': {}}}


class TheCarriedBlock(unittest.TestCase):
    def test_a_row_that_published_no_arabic_takes_the_maps_name(self):
        doc = doc_with([{'name_latin': 'James Tarkowski', 'name_ar_absent': 'not_published', 'player_id': 1}])
        r = b.a_star_row_asks_the_map_again(doc, MAP)
        row = doc['players']['home']['stars'][0]
        self.assertEqual(row['name_ar'], 'جيمس تاركوفسكي')
        self.assertEqual(row['name_ar_matched_by'], 'exact_name')
        self.assertNotIn('name_ar_absent', row)
        self.assertEqual(r, {'asked': 1, 'filled': 1})

    def test_a_row_that_already_has_arabic_is_not_asked(self):
        doc = doc_with([{'name_latin': 'James Tarkowski', 'name_ar': 'اسم آخر', 'name_ar_source': 'source'}])
        r = b.a_star_row_asks_the_map_again(doc, MAP)
        self.assertEqual(doc['players']['home']['stars'][0]['name_ar'], 'اسم آخر')
        self.assertEqual(r, {'asked': 0, 'filled': 0})

    def test_a_name_the_map_does_not_hold_is_asked_and_left_as_it_was(self):
        doc = doc_with([{'name_latin': 'Nobody At All', 'name_ar_absent': 'not_published'}])
        r = b.a_star_row_asks_the_map_again(doc, MAP)
        row = doc['players']['home']['stars'][0]
        self.assertNotIn('name_ar', row)
        self.assertEqual(row['name_ar_absent'], 'not_published')
        self.assertEqual(r, {'asked': 1, 'filled': 0})

    def test_the_count_it_reports_is_the_rows_it_looked_at(self):
        doc = doc_with([{'name_latin': 'James Tarkowski', 'name_ar_absent': 'not_published'},
                        {'name_latin': 'Nobody At All', 'name_ar_absent': 'not_published'},
                        {'name_latin': 'James Tarkowski', 'name_ar': 'اسم', 'name_ar_source': 'source'}])
        r = b.a_star_row_asks_the_map_again(doc, MAP)
        self.assertEqual(r['asked'], 2, 'the sweep did not reach every row that had no Arabic')
        self.assertEqual(r['filled'], 1)


if __name__ == '__main__':
    unittest.main()
