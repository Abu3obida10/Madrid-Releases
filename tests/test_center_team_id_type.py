"""A team id is an int, and an id that arrives as anything else is dropped and refilled, never coerced.

Owner 2026-12-09: ten rows of match_center.json carried `home_team_id: '7730'` - a string. No code path writes a
string: the row's base is the previous published row (`rec = dict(old)`) and the id fill only writes when the field
is None, so a string written once survived every build and the guard meant to correct it treated it as present.
Row 2026-12-05|14:20|ys:150412|ys:101713 proves it: a valid canon, and a string home id.

The rule: drop it, say why on the row, and let the canon or the key fill it again as an int. A silent int() would
let the string through looking correct and destroy the evidence that it arrived wrong.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_match_center as B  # noqa: E402


class AnIdThatIsNotAnIntIsDropped(unittest.TestCase):
    def test_a_string_id_is_dropped_with_the_reason(self):
        rec = {'home_team_id': '7730', 'away_team_id': 10179}
        got = B.drop_inherited_bad_ids(rec)
        self.assertEqual(got, {'home': '7730'})
        self.assertNotIn('home_team_id', rec)
        self.assertEqual(rec['away_team_id'], 10179)
        self.assertEqual(rec['team_id_not_int']['fields'], {'home': '7730'})

    def test_an_int_id_is_left_alone(self):
        rec = {'home_team_id': 7730, 'away_team_id': 10179}
        self.assertEqual(B.drop_inherited_bad_ids(rec), {})
        self.assertEqual(rec['home_team_id'], 7730)
        self.assertNotIn('team_id_not_int', rec)

    def test_a_missing_id_is_not_a_defect(self):
        rec = {'home_team_id': None}
        self.assertEqual(B.drop_inherited_bad_ids(rec), {})
        self.assertNotIn('team_id_not_int', rec)

    def test_a_bool_is_not_an_id(self):
        rec = {'home_team_id': True}
        self.assertEqual(B.drop_inherited_bad_ids(rec), {'home': True})
        self.assertNotIn('home_team_id', rec)

    def test_a_float_is_not_an_id(self):
        rec = {'away_team_id': 10179.0}
        self.assertEqual(B.drop_inherited_bad_ids(rec), {'away': 10179.0})

    def test_the_key_fills_it_when_the_canon_names_no_id(self):
        # nine of the ten rows carry `n:<name>` in the canon: the id was right, the type was wrong, so the key is
        # where it comes back from and the row does not lose its badge over a type
        rec = {'home_team_id': '7730', 'away_team_id': '10179',
               'canon': '2026-12-06T15:30:00Z|n:لوزان|n:سيون',
               'match_key': '2026-12-06|15:30|ys:7730|ys:10179'}
        B.drop_inherited_bad_ids(rec)
        self.assertIsNone(B.team_id_from_canon(rec['canon'], 'home'))
        self.assertEqual(B.key_side_id(rec['match_key'], 'home'), 7730)
        self.assertIsInstance(B.key_side_id(rec['match_key'], 'away'), int)

    def test_the_canon_fills_it_again_as_an_int(self):
        rec = {'home_team_id': '150412', 'away_team_id': '101713',
               'canon': '2026-12-05T14:20:00Z|ys:150412|ys:101713'}
        B.drop_inherited_bad_ids(rec)
        self.assertIsNone(rec.get('home_team_id'))
        rec['home_team_id'] = B.team_id_from_canon(rec['canon'], 'home')
        rec['away_team_id'] = B.team_id_from_canon(rec['canon'], 'away')
        self.assertEqual(rec['home_team_id'], 150412)
        self.assertIsInstance(rec['home_team_id'], int)
        self.assertEqual(rec['away_team_id'], 101713)


if __name__ == '__main__':
    unittest.main()
