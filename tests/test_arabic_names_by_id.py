#!/usr/bin/env python3
"""An Arabic name linked to a person by id, and never guessed.

Owner rule 2026-12-11 (parent): "العربي من نفس الصفحة اللي جابت الماتش، مربوط بالـid مش بالاسم المخمّن ... مفيش
تخمين. اسم مش متأكد منه أخطر من اسم ناقص." The three counters this step prints are the contract:
    names_linked_by_id N · names_still_needing_arabic N · names_guessed 0
`names_guessed` is zero because there is no code path that writes an Arabic name it was not handed, and the test
below pins that rather than measuring it.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import arabic_names_by_id as T  # noqa: E402
import build_match_details_feed as b  # noqa: E402


class TheTable(unittest.TestCase):
    def test_the_counters_are_the_three_the_owner_asked_for_and_nothing_is_guessed(self):
        doc = T.build_table(ROOT)
        counts = doc['counts']
        for key in ('names_linked_by_id', 'names_still_needing_arabic', 'names_guessed', 'conflicts'):
            self.assertIn(key, counts)
        self.assertEqual(counts['names_guessed'], 0)
        self.assertGreater(counts['names_linked_by_id'], 0, 'the step linked nothing at all')
        self.assertEqual(counts['names_linked_by_id'], len(doc['entries']))

    def test_every_entry_says_which_read_it_came_from(self):
        doc = T.build_table(ROOT)
        for key, e in doc['entries'].items():
            self.assertTrue(e.get('name_ar'), key)
            self.assertEqual(e.get('matched_by'), 'id')
            self.assertIn(e.get('read'), T.SOURCES)
            self.assertIn(e.get('space'), ('fotmob', '365'))


class NoGuessing(unittest.TestCase):
    def _tree(self, lineups, events=None, stars=None):
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        os.makedirs(os.path.join(root, 'lineups'))
        os.makedirs(os.path.join(root, 'match_details'))
        with open(os.path.join(root, 'lineups', 'a.json'), 'w', encoding='utf-8') as fh:
            json.dump(lineups, fh)
        if events is not None:
            with open(os.path.join(root, 'match_events.json'), 'w', encoding='utf-8') as fh:
                json.dump(events, fh)
        return root

    def test_one_id_with_two_arabic_names_is_a_conflict_and_is_left_out(self):
        root = self._tree({'home': {'starters': [{'player_id': 7, 'name_ar': 'أحمد', 'name_ar_source': 'source'}]},
                           'away': {'starters': [{'player_id': 7, 'name_ar': 'محمد', 'name_ar_source': 'source'}]}})
        doc = T.build_table(root)
        self.assertEqual(doc['counts']['conflicts'], 1)
        self.assertEqual(doc['entries'], {})
        self.assertEqual(doc['conflicts'][0]['id'], '7')

    def test_an_id_is_only_matched_inside_the_space_it_came_from(self):
        root = self._tree({'home': {'starters': [{'player_id': 7, 'name_ar': 'أحمد', 'name_ar_source': 'source'}]}},
                          events={'matches': [{'events': [{'player_id': 7, 'player_ar': 'محمد',
                                                           'player_id_source': '365scores athleteId'}]}]})
        doc = T.build_table(root)
        self.assertIn('player:fotmob:7', doc['entries'])
        self.assertIn('player:365:7', doc['entries'])
        self.assertEqual(doc['counts']['conflicts'], 0)

    def test_a_generated_spelling_is_not_a_read(self):
        root = self._tree({'home': {'starters': [{'player_id': 9, 'name_latin': 'Ahmed Ali',
                                                  'name_ar': 'احمد علي', 'name_ar_source': 'generated'}]}})
        doc = T.build_table(root)
        self.assertEqual(doc['entries'], {})
        # the Latin name is what still needs Arabic; the rule-built spelling is not a name a page stated
        self.assertIn('Ahmed Ali', doc['names_still_needing_arabic'])
        self.assertNotIn('احمد علي', doc['names_still_needing_arabic'])


class TheBuildAsksById(unittest.TestCase):
    """The table is a lane output, so this test builds its own: nothing here depends on a file having been written."""

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        os.makedirs(os.path.join(self.root, 'lineups'))
        with open(os.path.join(self.root, 'lineups', 'a.json'), 'w', encoding='utf-8') as fh:
            json.dump({'home': {'starters': [{'player_id': 4242, 'name_ar': 'كريستيان كاباسيلي',
                                              'name_ar_source': 'source'}]}}, fh)
        doc = T.build_table(self.root)
        os.makedirs(os.path.join(self.root, 'data'), exist_ok=True)
        with open(os.path.join(self.root, T.TABLE), 'w', encoding='utf-8') as fh:
            json.dump(doc, fh, ensure_ascii=False)
        self._saved, T.ROOT = T.ROOT, self.root

    def tearDown(self):
        T.ROOT = self._saved

    def test_a_star_row_with_an_id_and_no_arabic_takes_the_tables_name(self):
        row = b.player_entry({'player_id': 4242, 'name_latin': 'Cristian Cappasilli'}, ({}, {}), {})
        self.assertEqual(row['name_ar'], 'كريستيان كاباسيلي')
        self.assertEqual(row['name_ar_matched_by'], 'player_id')

    def test_an_id_the_table_does_not_hold_still_says_the_arabic_is_missing(self):
        row = b.player_entry({'player_id': 999999999, 'name_latin': 'Nobody At All'}, ({}, {}), {})
        # no Arabic, and nothing invented in its place: the row keeps the Latin name and says nothing it cannot back
        self.assertNotIn('name_ar', row)
        self.assertEqual(row['name_latin'], 'Nobody At All')


if __name__ == '__main__':
    unittest.main()
