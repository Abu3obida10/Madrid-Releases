"""A form block on one side only says why the other side is blank.

2026-12-10: 117 published fixtures carried one team's last five and nothing for the other, and not one of them
carried a reason - `absent` answers for a field, so a field with one side in it counted as present. A reader
looking at the blank half had nothing to read, and the counters counted the fixture once. The record answers per
side now, and the two sides are counted apart.

These tests call the writer and then read the document it produced, so they hold the record rather than the code.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_match_details_feed as B  # noqa: E402

WITH_FORM = {'form': [{'home': 'A', 'away': 'B', 'result': 'W'}]}


def doc(**sides):
    return {'form': dict((s, {'last5': [{'opponent': 'x'}]}) for s in sides), 'absent': {}}


class TheBlankSideSaysWhy(unittest.TestCase):
    def test_a_page_that_was_read_and_carries_form_is_named(self):
        d = doc(away='right')
        B.record_form_absence(d, '10189', '9789', {'10189': WITH_FORM, '9789': WITH_FORM})
        self.assertEqual(d['absent'], {'form.home': 'team_page_has_form_not_published'},
                         'the side the build could have published and did not is the one a reader must see')

    def test_a_side_whose_page_was_never_fetched_is_named(self):
        d = doc(away='right')
        B.record_form_absence(d, '10189', '9789', {'9789': WITH_FORM})
        self.assertEqual(d['absent'], {'form.home': 'no_team_page'})

    def test_a_page_read_without_form_is_named(self):
        d = doc(home='left')
        B.record_form_absence(d, '10189', '9789', {'10189': WITH_FORM, '9789': {'form': []}})
        self.assertEqual(d['absent'], {'form.away': 'team_page_without_form'})

    def test_a_side_with_no_team_id_is_named(self):
        d = doc(home='left')
        B.record_form_absence(d, '10189', None, {'10189': WITH_FORM})
        self.assertEqual(d['absent'], {'form.away': 'no_fotmob_team_id'})

    def test_a_form_on_both_sides_records_nothing(self):
        d = doc(home='left', away='right')
        written = B.record_form_absence(d, '10189', '9789', {'10189': WITH_FORM, '9789': WITH_FORM})
        self.assertEqual((written, d['absent']), (0, {}))

    def test_the_field_level_reason_still_stands_when_both_sides_are_blank(self):
        """`absent['form']` is what every other reader already reads; a blank field still answers for itself."""
        empty = {}
        self.assertEqual(B.form_absent_reason('10189', '9789', empty), 'no_team_page')
        self.assertEqual(B.form_absent_reason(None, None, empty), 'no_fotmob_team_id')
        self.assertEqual(B.form_absent_reason('10189', '9789', {'10189': {'form': []}, '9789': {'form': []}}),
                         'team_page_without_form')


if __name__ == '__main__':
    unittest.main()
