"""A competition with no data and no status stops the build instead of publishing a blank tab.

The empty-state pass fills the Arabic sentence, the machine code and the technical
sentence from `status`, and it skips an entry that has none - so an entry written without a status published empty and
wordless, and the screen drew a tab with nothing on it. This is the "zero that means the fact is missing" defect: the
reader cannot tell "no table exists in the source" from "nobody filled this in". A refusal is the only answer a later
build cannot mistake for a thin screen, so the guard raises rather than counts.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import build_competition_tables as B  # noqa: E402


class EmptyWithoutStateStopsTheBuild(unittest.TestCase):
    def test_an_empty_competition_with_no_status_is_refused(self):
        doc = {'competitions': {'كأس بلا حالة': {'tables': [], 'row_count': 0}}}
        with self.assertRaises(ValueError):
            B.assert_empty_competitions_say_why(doc, 'probe')

    def test_the_refusal_names_the_competition(self):
        doc = {'competitions': {'كأس بلا حالة': {'tables': []}}}
        try:
            B.assert_empty_competitions_say_why(doc, 'probe')
        except ValueError as e:
            self.assertIn('كأس بلا حالة', str(e))
            self.assertIn('probe', str(e))
        else:
            self.fail('the build accepted an empty competition with no status')

    def test_a_competition_with_a_state_passes(self):
        doc = {'competitions': {'كأس بلا جدول': {'tables': [], 'row_count': 0, 'status': 'no_table_in_source'}}}
        self.assertEqual(B.assert_empty_competitions_say_why(doc, 'probe'), 0)

    def test_a_competition_with_data_passes_without_a_state(self):
        doc = {'competitions': {'دوري': {'tables': [{'rows': [{'rank': 1}]}], 'row_count': 1}}}
        self.assertEqual(B.assert_empty_competitions_say_why(doc, 'probe'), 0)

    def test_a_scorers_entry_with_rows_passes_and_an_empty_one_without_a_state_does_not(self):
        ok = {'competitions': {'دوري': {'scorers': [{'player_ar': 'لاعب'}], 'assists': []}}}
        self.assertEqual(B.assert_empty_competitions_say_why(ok, 'probe'), 0)
        bad = {'competitions': {'دوري': {'scorers': [], 'assists': []}}}
        with self.assertRaises(ValueError):
            B.assert_empty_competitions_say_why(bad, 'probe')

    def test_the_pass_does_not_fill_a_missing_status_so_the_guard_is_the_only_answer(self):
        # if apply_empty_state_ar invented a status this guard could never fire; it must stay silent here
        doc = {'competitions': {'كأس بلا حالة': {'tables': [], 'row_count': 0}}}
        B.apply_empty_state_ar(doc)
        self.assertFalse(doc['competitions']['كأس بلا حالة'].get('status'))
        self.assertFalse(doc['competitions']['كأس بلا حالة'].get('reason_ar'))
        with self.assertRaises(ValueError):
            B.assert_empty_competitions_say_why(doc, 'probe')


if __name__ == '__main__':
    unittest.main()
