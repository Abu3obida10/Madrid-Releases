#!/usr/bin/env python3
"""A held form keeps the longer window, and a shorter read from the source says so.

2026-12-19 (parent 03:26): competition_standings.json was refused on every run for 150 minutes over ten leaves under
one entry - الدوري الليبي / المجموعة ب / التحدي / form_held/value/#4. The held copy carried five results, the row it was
rebuilt from carried four, so the record of the longer window was replaced by the shorter one and declared_drops saw a
loss. Ten leaves held the standings screen for two and a half hours.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_competition_tables as T


def doc_with(form, held_value=None):
    row = {'name_ar': 'التحدي', 'form': list(form), 'read_at': '2026-12-19T01:06:25Z'}
    if held_value is not None:
        row['form_held'] = {'value': list(held_value), 'reads': 1, 'as_of': '2026-12-18T20:00:00Z',
                            'since': '2026-12-18T20:00:00Z', 'at': '2026-12-18T20:00:00Z'}
    return {'competitions': {'الدوري الليبي': {'tables': [{'name_ar': 'المجموعة ب', 'rows': [row]}]}}}


class AHeldFormKeepsTheLongerWindow(unittest.TestCase):
    def test_the_held_value_does_not_shrink_with_the_row_it_came_from(self):
        # the shape the refusal showed: the published row's own form had already come back at four, while the held
        # copy still recorded the five it was held from, and the rebuild replaced the five with the four.
        on_disk = doc_with(['W', 'W', 'L', 'D'], held_value=['W', 'W', 'L', 'D', 'D'])
        new = doc_with(['W', 'W', 'L'])
        T.hold_shorter_forms(new, on_disk)
        row = new['competitions']['الدوري الليبي']['tables'][0]['rows'][0]
        self.assertEqual(row['form_held']['value'], ['W', 'W', 'L', 'D', 'D'],
                         'the longer published window is kept, not replaced by the shorter read')
        self.assertEqual(row['form_shortened_from_source']['lengths'], [5, 4])
        self.assertEqual(row['form_shortened_from_source']['from_source'], ['W', 'W', 'L', 'D'])

    def test_a_hold_that_ends_keeps_its_record(self):
        # the second shape of the same refusal: the form came back to its length, the held block was popped, and the
        # ten leaves it carried read as a loss to declared_drops.
        on_disk = doc_with(['W', 'W', 'L', 'D'], held_value=['W', 'W', 'L', 'D', 'D'])
        new = doc_with(['W', 'W', 'L', 'D', 'W'])
        T.hold_shorter_forms(new, on_disk)
        row = new['competitions']['الدوري الليبي']['tables'][0]['rows'][0]
        self.assertIn('form_held', row, 'the record of the hold is not removed')
        self.assertTrue(row['form_held']['released'])
        self.assertEqual(row['form_held']['value'], ['W', 'W', 'L', 'D', 'D'])

    def test_a_row_the_source_does_not_print_still_stops(self):
        on_disk = doc_with(['W', 'W', 'L', 'D'], held_value=['W', 'W', 'L', 'D', 'D'])
        new = {'competitions': {'الدوري الليبي': {'tables': [{'name_ar': 'المجموعة ب', 'rows': []}]}}}
        T.hold_shorter_forms(new, on_disk)
        self.assertEqual(new['competitions']['الدوري الليبي']['tables'][0]['rows'], [])


if __name__ == '__main__':
    unittest.main()
