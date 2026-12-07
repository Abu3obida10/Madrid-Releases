"""The alias applier must move the one row an entry names, and refuse rather than move another.

Owner 2026-12-07 07:42Z: "make apply_alias_ids refuse unless the row is in the exact state the entry
names and never resolve through legacy_keys". On 2026-12-07 the sweep matched rows by canon name and
followed legacy keys, so three entries landed on rows they were not written for, two of them today's
cards, and nothing on a card would have looked wrong.

Run: python3 -m unittest tests.test_apply_alias_ids_scope -v   (stdlib only, no network)
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'scripts'))

import apply_alias_ids as app  # noqa: E402


def row(key, home_cid, away_cid, legacy=None, home_id=None, away_id=None):
    return {
        'match_key': key,
        'canon': '2026-12-07T18:00:00Z|%s|%s' % (home_cid, away_cid),
        'legacy_keys': list(legacy or []),
        'home_team_id': home_id,
        'away_team_id': away_id,
    }


def entry(key, side, from_cid, to_cid):
    return {'match_key': key, 'side': side, 'from_cid': from_cid, 'to_cid': to_cid,
            'verified_by': 'test'}


class Scope(unittest.TestCase):
    def test_a_shared_legacy_key_does_not_pull_in_another_row(self):
        target = row('K1', 'ys:1|n:القادسية', 'ys:2|n:الشمال', legacy=['K0'])
        other = row('K9', 'ys:3|n:القادسية', 'ys:4|n:الاخرى', legacy=['K1'])
        rows = [target, other]
        applied, already, absent, refused, why = app.apply_to_rows(
            rows, entry('K1', 'home', 'ys:1', 'ys:101714'), centre=True)
        self.assertEqual((applied, already, absent, refused), (1, 0, 0, 0), why)
        self.assertEqual(target['canon'].split('|')[1], 'ys:101714')
        self.assertEqual(other['canon'].split('|')[1], 'ys:3', 'the other row must not move')
        self.assertIsNone(other['home_team_id'])

    def test_a_key_that_exists_only_as_a_legacy_key_is_absent_not_a_hit(self):
        other = row('K9', 'ys:3|n:القادسية', 'ys:4|n:الاخرى', legacy=['K1'])
        applied, already, absent, refused, why = app.apply_to_rows(
            [other], entry('K1', 'home', 'ys:3', 'ys:101714'), centre=True)
        self.assertEqual((applied, already, absent, refused), (0, 0, 1, 0), why)
        self.assertEqual(other['canon'].split('|')[1], 'ys:3')

    def test_two_rows_reading_the_same_name_refuse_instead_of_picking_one(self):
        a = row('K1', 'ys:1|n:النصر', 'ys:2|n:الجهراء')
        b = row('K2', 'ys:1|n:النصر', 'ys:4|n:شباب')
        applied, already, absent, refused, why = app.apply_to_rows(
            [a, b], entry('K1', 'home', 'ys:1', 'ys:101710'), centre=True)
        self.assertEqual((applied, already, absent, refused), (0, 0, 0, 1), why)
        self.assertIn('same name', why)
        self.assertEqual(a['canon'].split('|')[1], 'ys:1', 'nothing may be written on a refusal')
        self.assertEqual(b['canon'].split('|')[1], 'ys:1')

    def test_a_row_not_in_the_named_state_refuses(self):
        a = row('K1', 'ys:7|n:النصر', 'ys:2|n:الجهراء')
        applied, already, absent, refused, why = app.apply_to_rows(
            [a], entry('K1', 'home', 'ys:1', 'ys:101710'), centre=True)
        self.assertEqual((applied, already, absent, refused), (0, 0, 0, 1), why)
        self.assertIn('expects', why)

    def test_a_row_already_carrying_the_target_is_already(self):
        a = row('K1', 'ys:101710|n:النصر', 'ys:2|n:الجهراء', home_id=101710)
        applied, already, absent, refused, why = app.apply_to_rows(
            [a], entry('K1', 'home', 'ys:1', 'ys:101710'), centre=True)
        self.assertEqual((applied, already, absent, refused), (0, 1, 0, 0), why)


if __name__ == '__main__':
    unittest.main()
