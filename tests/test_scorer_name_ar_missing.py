"""A row with no Arabic name says so, and the Latin name goes where it belongs.

2026-12-08 (main): 82 rows in competition_scorers.json carried a Latin name inside the Arabic field. The field is
what the app prints on the scorers line, so the row claimed to be Arabic and was not. The measurement: 0 of the 78
distinct names had an Arabic counterpart at 365 (its athlete record answers Latin for all 63 with an id, and the name
search resolved none). Nothing is transliterated here: the Latin name stays on the row as player_en, and the row says
name_ar_missing instead of wearing an Arabic label it does not have.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import build_competition_tables as B  # noqa: E402


def rec(scorers, assists=None):
    return {'status': 'ok', 'scorers': scorers, 'assists': assists or []}


class T(unittest.TestCase):
    def setUp(self):
        # A name in KNOWN_NAMES is not searched again, which keeps these tests off the network.
        self.seen = set(B.KNOWN_NAMES)
        B.KNOWN_NAMES |= {'Moses Dyer', 'Balša Sekulic'}

    def tearDown(self):
        B.KNOWN_NAMES.clear()
        B.KNOWN_NAMES |= self.seen

    def test_a_latin_name_leaves_the_arabic_field_and_is_marked(self):
        r = rec([{'player_ar': 'Moses Dyer', 'player_en': None, 'team_ar': 'فنوم بينه كراون', 'value': 3}])
        B.apply_name_map(r, {})
        row = r['scorers'][0]
        self.assertIsNone(row['player_ar'])
        self.assertEqual(row['player_en'], 'Moses Dyer')
        self.assertTrue(row['name_ar_missing'])
        self.assertEqual(r['names_ar_missing'], 1)

    def test_an_arabic_name_is_left_alone(self):
        r = rec([{'player_ar': 'أحمد سيد زيزو', 'player_en': 'زيزو', 'team_ar': 'الأهلي', 'value': 2}])
        B.apply_name_map(r, {})
        row = r['scorers'][0]
        self.assertEqual(row['player_ar'], 'أحمد سيد زيزو')
        self.assertNotIn('name_ar_missing', row)
        self.assertNotIn('names_ar_missing', r)

    def test_an_existing_latin_field_is_not_overwritten(self):
        r = rec([{'player_ar': 'Balša Sekulic', 'player_en': 'B. Sekulic', 'team_ar': 'غانغوون', 'value': 3}])
        B.apply_name_map(r, {})
        row = r['scorers'][0]
        self.assertIsNone(row['player_ar'])
        self.assertEqual(row['player_en'], 'B. Sekulic')
        self.assertTrue(row['name_ar_missing'])

    def test_a_name_the_map_resolves_keeps_its_arabic(self):
        r = rec([{'player_ar': None, 'player_en': 'Moses Dyer', 'team_ar': 'فنوم بينه كراون', 'value': 3}])
        B.apply_name_map(r, {'Moses Dyer': {'ar': 'موسيس داير'}})
        row = r['scorers'][0]
        self.assertEqual(row['player_ar'], 'موسيس داير')
        self.assertNotIn('name_ar_missing', row)
        self.assertNotIn('names_ar_missing', r)


if __name__ == '__main__':
    unittest.main()
