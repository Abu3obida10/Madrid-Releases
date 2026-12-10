"""A label on a cell says which read stood behind it this run, never which build wrote it last.

Pipeline parent 2026-12-10 (15:21): "a row the run does not judge keeps the label of an older build" is the same
defect as a state word standing in for evidence, one field over. Measured on the centre at 2737b7f9: `stadium_source`
held 13 values and 10 of them named `frozen_2026-12-06` while every page in the file was read on 2026-12-10, so the
label named a read that never happened for that row.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import build_match_center as B  # noqa: E402


class ALabelIsNotARead(unittest.TestCase):
    def test_a_label_from_an_older_build_does_not_survive_the_pass(self):
        rec = {'match_key': 'k', 'round_source': 'frozen_2026-12-06', 'stadium_source': 'frozen_2026-12-06'}
        self.assertEqual(sorted(B.clear_page_labels(rec)), ['round_source', 'stadium_source'])
        self.assertNotIn('round_source', rec)
        self.assertNotIn('stadium_source', rec)

    def test_a_row_with_no_label_is_left_alone(self):
        rec = {'match_key': 'k', 'round_ar': 'الجولة 6'}
        self.assertEqual(B.clear_page_labels(rec), [])
        self.assertEqual(rec, {'match_key': 'k', 'round_ar': 'الجولة 6'})

    def test_only_the_two_page_labels_are_cleared(self):
        """Every other field on the row is the row's own: the pass removes a label, never a value."""
        rec = {'match_key': 'k', 'round_source': 'frozen_2026-12-06', 'round_ar': 'الجولة 6',
               'round_ar_provenance': {'source': 'ys_match_page'}, 'stadium_source': 'live',
               'stadium_ar': 'استاد', 'read_at_utc': '2026-12-10T13:11:16Z'}
        B.clear_page_labels(rec)
        self.assertEqual(rec['round_ar'], 'الجولة 6')
        self.assertEqual(rec['stadium_ar'], 'استاد')
        self.assertEqual(rec['round_ar_provenance'], {'source': 'ys_match_page'})
        self.assertEqual(rec['read_at_utc'], '2026-12-10T13:11:16Z')


if __name__ == '__main__':
    unittest.main()
