#!/usr/bin/env python3
"""Three empty states stay three codes.

03:49 Cairo (parent): `STATUS_RENAMES` renamed `no_competition` to `no_source` before `REASON_CODE`
could look it up, so `competition_unknown` - "an id this build never confirmed" in the docstring's own words - was
unreachable, and the Arabic sentence written for it could never be shown. The one published row that should carry it
(«كأس عاصمة مصر») said "the source has no such competition" while its own `reason` said "no competition by this name
in the feed": two different facts collapsed into one state, and the docstring two lines above claimed they stayed
three.
"""
import importlib.util
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

_spec = importlib.util.spec_from_file_location('build_competition_tables', os.path.join(ROOT, 'scripts',
                                                                                       'build_competition_tables.py'))
B = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(B)


def stated(status):
    doc = {'competitions': {'مسابقة': {'status': status, 'reason': 'written for a developer'}}}
    B.apply_empty_state_ar(doc)
    return doc['competitions']['مسابقة']


class ThreeFactsThreeCodes(unittest.TestCase):
    def test_a_name_the_feed_does_not_carry_keeps_its_own_state_and_code(self):
        rec = stated('no_competition')
        self.assertEqual(rec['status'], 'no_competition', 'the state was renamed into another fact')
        self.assertEqual(rec['reason_code'], 'competition_unknown')

    def test_a_competition_the_source_does_not_carry_is_a_different_code(self):
        rec = stated('no_source')
        self.assertEqual(rec['status'], 'no_source')
        self.assertEqual(rec['reason_code'], 'source_missing_competition')

    def test_the_two_codes_are_not_the_same_code(self):
        self.assertNotEqual(stated('no_competition')['reason_code'], stated('no_source')['reason_code'])

    def test_a_knockout_is_still_renamed_to_the_name_the_screen_reads(self):
        rec = stated('no_table')
        self.assertEqual(rec['status'], 'no_table_in_source')
        self.assertIn(rec['reason_code'], ('source_has_no_table', 'no_table_in_file'))

    def test_the_arabic_sentence_for_each_state_is_reachable(self):
        for status in ('no_competition', 'no_source', 'no_table', 'unreachable'):
            rec = stated(status)
            self.assertIsNotNone(rec.get('reason_ar'), status)
            self.assertNotEqual(rec['reason_ar'], '', status)


if __name__ == '__main__':
    unittest.main()
