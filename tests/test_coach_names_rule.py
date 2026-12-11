#!/usr/bin/env python3
"""A coach's Arabic comes from the curated coach table, and the table is asked before the player map.

The rule, the same one the referee table keeps: Arabic when the page that named the coach states it or a person
reviewed it, and never a spelling built from the Latin. `build_coach` used to answer a coach from
`player_names_ar.json` - a map of players - which is a claim about a string, not about this coach, and it left
every coach the map did not hold in Latin.
"""
import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

import build_match_details_feed as b  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TABLE = os.path.join(ROOT, 'data', 'coach_names_ar.json')
ARABIC = ('\u0600', '\u06ff')


def has_arabic(value):
    return any(ARABIC[0] <= c <= ARABIC[1] for c in str(value or ''))


class TheTableItself(unittest.TestCase):
    def setUp(self):
        with open(TABLE, encoding='utf-8') as fh:
            self.doc = json.load(fh)
        self.entries = self.doc['entries']

    def test_every_entry_states_an_arabic_name_and_where_it_came_from(self):
        self.assertTrue(self.entries)
        for key, e in self.entries.items():
            self.assertTrue(e.get('name_latin'), key)
            self.assertTrue(has_arabic(e.get('name_ar')), key)
            self.assertIn(e.get('name_ar_source'), ('source', 'reviewed_transliteration'), key)
            if e['name_ar_source'] == 'source':
                self.assertTrue(e.get('source'), key)
            else:
                self.assertTrue(e.get('reviewed_by'), key)
                self.assertTrue(e.get('reviewed_at'), key)

    def test_the_counts_describe_the_entries(self):
        c = self.doc['counts']
        self.assertEqual(c['entries'], len(self.entries))
        self.assertEqual(c['source_stated'],
                         sum(1 for e in self.entries.values() if e['name_ar_source'] == 'source'))
        self.assertEqual(c['reviewed_transliteration'],
                         sum(1 for e in self.entries.values()
                             if e['name_ar_source'] == 'reviewed_transliteration'))

    def test_a_spelling_reviewed_by_a_person_says_so(self):
        # a reviewed spelling is the agent's word, so it is marked as such and can be found and corrected
        reviewed = [e for e in self.entries.values() if e['name_ar_source'] == 'reviewed_transliteration']
        self.assertTrue(reviewed)
        for e in reviewed:
            self.assertIn('no Latin name on screen', e.get('source', ''))


class TheLookup(unittest.TestCase):
    def test_a_name_is_found_whatever_its_accents_and_dots(self):
        e = b.coach_ar_lookup('Cosmin Olăroiu')
        self.assertIsNotNone(e)
        self.assertEqual(e['name_ar'], b.coach_ar_lookup('Cosmin Olaroiu')['name_ar'])

    def test_a_name_the_table_does_not_hold_answers_nothing(self):
        self.assertIsNone(b.coach_ar_lookup('Nobody At All'))
        self.assertIsNone(b.coach_ar_lookup(''))


class TheBuildAsksTheTable(unittest.TestCase):
    TB = {'source_url': 'u', 'read_at_utc': 't'}

    def test_a_coach_the_team_page_only_built_by_rule_is_published_in_the_tables_arabic(self):
        # 'Okan Buruk' is in the table; the team block's own spelling is rule-built and must not be what goes out
        tb_coach = {'name_latin': 'Okan Buruk', 'name_ar': 'اوكان بوروك', 'name_ar_source': 'generated'}
        r = b.build_coach(None, {}, tb_coach, self.TB)
        self.assertEqual(r['name_ar'], b.coach_ar_lookup('Okan Buruk')['name_ar'])
        self.assertEqual(r['name_ar_via'], 'data/coach_names_ar.json')
        self.assertNotIn('name_ar_absent', r)
        # the rule-built spelling is not carried beside it either
        self.assertNotEqual(r['name_ar'], 'اوكان بوروك')

    def test_a_coach_the_table_does_not_hold_still_publishes_latin_and_says_why(self):
        tb_coach = {'name_latin': 'Nobody At All', 'name_ar': 'x', 'name_ar_source': 'generated'}
        r = b.build_coach(None, {}, tb_coach, self.TB)
        self.assertNotIn('name_ar', r)
        self.assertEqual(r.get('name_ar_absent'), 'not_published')

    def test_the_table_is_asked_before_the_player_map(self):
        # a spelling kept for this coach beats one kept for a player who happens to share the string
        tb_coach = {'name_latin': 'Okan Buruk', 'name_ar': 'اوكان بوروك', 'name_ar_source': 'generated'}
        with mock.patch.object(b.names_guard, 'arabic_from_map', return_value='من-الخريطة') as ask:
            r = b.build_coach(None, {}, tb_coach, self.TB)
        self.assertEqual(r['name_ar'], b.coach_ar_lookup('Okan Buruk')['name_ar'])
        self.assertNotEqual(r['name_ar'], 'من-الخريطة')
        ask.assert_not_called()


if __name__ == '__main__':
    unittest.main()
