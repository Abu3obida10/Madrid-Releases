#!/usr/bin/env python3
"""Tests for build_club_profile.py: what the page states, and what happens when it states nothing.

The failure this file guards against is not a crash. It is a club profile that renders a dash, an empty
string or a zero where the source said nothing, and a stadium that came from the wrong place. So the
assertions are about absence as much as about values.
"""
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_club_profile as b  # noqa: E402

PAGE = '''<!DOCTYPE html><html><head><meta charSet="utf-8"/></head><body>
<script id="__NEXT_DATA__" type="application/json">{"props":{"pageProps":{"details":{"id":10003,"type":"team",
"name":"Swansea City","latestSeason":"2026/2027","shortName":"Swansea","country":"WAL"},
"primaryLeagueId":48,"primaryLeagueName":"Championship","teamColor":"#121212",
"venue":{"widget":{"name":"Swansea.com Stadium","location":["51.63","-3.93"],"city":"Swansea"},
"statPairs":[["Surface","Grass"],["Capacity",21088],["Opened",2005]]}}}}</script>
</body></html>'''

NO_VENUE = '''<!DOCTYPE html><html><body><script id="__NEXT_DATA__" type="application/json">
{"details":{"id":101599,"type":"team","name":"Al-Riffa","country":"BHR"},"primaryLeagueId":415,
"primaryLeagueName":"Bahraini Premier League","teamColor":"#0B5D1E"}</script></body></html>'''

STRING_CAPACITY = '''<!DOCTYPE html><html><body><script id="__NEXT_DATA__" type="application/json">
{"details":{"id":42,"type":"team","name":"Test FC","country":"EGY"},
"venue":{"widget":{"name":"Test Ground","city":"Cairo"},"statPairs":[["Capacity","21088"]]}}</script>
</body></html>'''


class ParseTest(unittest.TestCase):
    def test_every_stated_field_is_read(self):
        out = b.parse_team_page(PAGE, 10003)
        self.assertEqual(out['name_latin'], 'Swansea City')
        self.assertEqual(out['country_code'], 'WAL')
        self.assertEqual(out['season'], '2026/2027')
        self.assertEqual(out['league'], {'id': 48, 'name_latin': 'Championship'})
        self.assertEqual(out['colour'], '#121212')
        self.assertEqual(out['city'], 'Swansea')
        self.assertEqual(out['stadium'], {'name_latin': 'Swansea.com Stadium', 'capacity': 21088,
                                          'surface': 'Grass', 'opened': 2005})

    def test_a_page_for_another_team_yields_nothing(self):
        # FotMob answers a generic page for an id it does not carry; it must not become a club profile
        self.assertEqual(b.parse_team_page(PAGE, 999999), {})

    def test_no_venue_widget_means_no_stadium_and_no_city(self):
        out = b.parse_team_page(NO_VENUE, 101599)
        self.assertNotIn('stadium', out)
        self.assertNotIn('city', out)
        self.assertEqual(out['name_latin'], 'Al-Riffa')
        self.assertEqual(out['country_code'], 'BHR')

    def test_a_capacity_the_page_does_not_state_as_a_number_is_not_coerced(self):
        out = b.parse_team_page(STRING_CAPACITY, 42)
        self.assertEqual(out['stadium'], {'name_latin': 'Test Ground'})

    def test_nothing_parsed_is_ever_empty_or_a_placeholder(self):
        for page, tid in ((PAGE, 10003), (NO_VENUE, 101599), (STRING_CAPACITY, 42)):
            for key, val in _leaves(b.parse_team_page(page, tid)):
                self.assertIsNotNone(val, key)
                self.assertNotEqual(val, '', key)
                self.assertNotEqual(val, '-', key)
                self.assertNotEqual(val, 'unknown', key)
                self.assertNotEqual(val, 'غير معروف', key)


def _leaves(obj, path=''):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from _leaves(v, '%s.%s' % (path, k) if path else k)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _leaves(v, '%s[%d]' % (path, i))
    else:
        yield path, obj


class BuiltFileTest(unittest.TestCase):
    """The published file, if it is in the tree: every field covered by a read, nothing invented."""

    def setUp(self):
        self.path = os.path.join(ROOT, 'club_profile/index.json')
        if not os.path.exists(self.path):
            self.skipTest('club_profile/index.json not built in this tree')
        with open(self.path, encoding='utf-8') as f:
            self.doc = json.load(f)

    def test_every_entry_is_covered_by_a_read(self):
        for tid, entry in self.doc['teams'].items():
            self.assertEqual(entry['team_id'], int(tid))
            read = entry['read']
            self.assertTrue(read['source_url'].startswith('https://www.fotmob.com/teams/'))
            self.assertRegex(read['read_at_utc'], r'^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$')
            self.assertEqual(entry['fields'], sorted(entry['fields']))
            self.assertIn('name_latin', entry['fields'])
            for f in entry['fields']:
                self.assertIn(f, entry, '%s claims field %s it does not carry' % (tid, f))

    def test_no_placeholder_reaches_the_served_file(self):
        for tid, entry in self.doc['teams'].items():
            for key, val in _leaves(entry):
                self.assertIsNotNone(val, '%s.%s' % (tid, key))
                self.assertNotEqual(val, '', '%s.%s' % (tid, key))
                self.assertNotEqual(val, '-', '%s.%s' % (tid, key))
                self.assertNotEqual(val, 'N/A', '%s.%s' % (tid, key))

    def test_capacity_is_an_integer_a_screen_can_print(self):
        for tid, entry in self.doc['teams'].items():
            cap = (entry.get('stadium') or {}).get('capacity')
            if cap is None:
                continue
            self.assertIsInstance(cap, int, tid)
            self.assertGreater(cap, 0, tid)

    def test_counts_match_the_entries(self):
        c = self.doc['counts']
        self.assertEqual(c['teams'], len(self.doc['teams']))
        self.assertEqual(c['with_stadium'],
                         sum(1 for e in self.doc['teams'].values() if e.get('stadium')))
        self.assertEqual(c['with_city'], sum(1 for e in self.doc['teams'].values() if e.get('city')))


if __name__ == '__main__':
    unittest.main()
