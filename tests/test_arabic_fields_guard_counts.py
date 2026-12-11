#!/usr/bin/env python3
"""The `_ar` rule reports how many fields it walked, and the one field it must leave alone.

Owner rule 2026-12-11 (parent): a guard that walks a collection has to say how many rows it saw. On this date one
guard in this tree had been green while reading `players.<side>` as a list, so it never reached a star row and 2,699
Latin names stayed under `name_ar`. The count is the thing that makes that visible, so the count is what is tested.
"""
import io
import json
import os
import sys
import unittest
from contextlib import redirect_stdout

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import arabic_fields  # noqa: E402
import build_match_details_feed as b  # noqa: E402


class TheSharedRule(unittest.TestCase):
    def test_it_reports_how_many_fields_it_looked_at(self):
        doc = {'teams': {'home': {'city_ar': 'Los Angeles, California'}},
               'players': {'home': {'stars': [{'name_ar': 'Abubakr Rahmonqulov'}]}},
               'goals': [{'assist_ar': 'C. Reilly'}]}
        counts = arabic_fields.scrub(doc)
        self.assertEqual(counts['scanned'], 3)
        self.assertEqual(len(counts['moved']), 3)
        self.assertEqual(doc['players']['home']['stars'][0]['name_ar'], None)
        self.assertEqual(doc['players']['home']['stars'][0]['name_latin'], 'Abubakr Rahmonqulov')

    def test_a_field_that_states_there_is_no_arabic_source_is_left_alone(self):
        doc = {'competitions': {'الدوري': {'no_source_ar': 'nothing read this cycle'}}}
        arabic_fields.scrub(doc)
        self.assertEqual(doc['competitions']['الدوري']['no_source_ar'], 'nothing read this cycle')

    def test_the_report_line_carries_the_count(self):
        out = io.StringIO()
        with redirect_stdout(out):
            arabic_fields.report('probe', {'scanned': 7, 'moved': ['a'], 'dropped': [], 'removed': []})
        line = out.getvalue()
        self.assertIn('probe', line)
        self.assertIn('7', line)


class TheFeedGuardCountsToo(unittest.TestCase):
    def test_a_real_document_reports_the_fields_it_walked(self):
        with open(os.path.join(ROOT, 'match_details', '2026_11_29_01_30_ys_867280_ys_1427963.json'),
                  encoding='utf-8') as fh:
            doc = json.load(fh)
        r = b.a_field_states_the_language_it_is_in(doc)
        self.assertGreater(r['scanned'], 0, 'the guard walked no field at all')

    def test_the_count_does_not_depend_on_where_the_rows_live(self):
        # one `_ar` field under a star row: the count says it was seen, and the value moves
        doc = {'players': {'home': {'stars': [{'name_ar': 'Klemen Mihelak'}]}}}
        r = b.a_field_states_the_language_it_is_in(doc)
        self.assertEqual(r['scanned'], 1)
        self.assertEqual(doc['players']['home']['stars'][0].get('name_latin'), 'Klemen Mihelak')

    def test_a_second_pass_finds_nothing_left(self):
        doc = {'teams': {'home': {'city_ar': 'Los Angeles, California'}},
               'players': {'home': {'stars': [{'name_ar': 'Klemen Mihelak'}]}}}
        b.a_field_states_the_language_it_is_in(doc)
        again = b.a_field_states_the_language_it_is_in(doc)
        self.assertEqual(again['moved'], [])
        self.assertEqual(again['dropped'], [])


if __name__ == '__main__':
    unittest.main()
