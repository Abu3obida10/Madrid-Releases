"""A count without a field path is a number without a subject.

Owner 2026-12-13: `commentator` vs `commentator_ar`, and `commentator_read_at_utc` vs
`commentator_provenance.read_at_utc`, made three numbers look like contradictions in one night. The rule is that
anything printing a count names the file and the whole dotted path.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import field_path as F  # noqa: E402


class ACounterNamesItsField(unittest.TestCase):
    def test_the_file_and_the_whole_path(self):
        self.assertEqual(F.path('match_center.json', 'commentator_provenance.read_at_utc'),
                         'match_center.json:commentator_provenance.read_at_utc')

    def test_a_value_reads_as_an_equation(self):
        self.assertEqual(F.in_doc('match_center.json', 'commentator_ar', 358),
                         "match_center.json:commentator_ar = 358")

    def test_an_empty_field_name_is_refused(self):
        with self.assertRaises(ValueError):
            F.path('match_center.json', '')

    def test_the_shape_that_caused_the_confusion_is_visible(self):
        # two fields that share a last segment and mean different things
        self.assertTrue(F.same_last_segment('commentator_read_at_utc', 'commentator_provenance.read_at_utc'))
        self.assertFalse(F.same_last_segment('commentator_ar', 'commentator_provenance.source'))

    def test_the_centre_counter_names_its_field(self):
        src = open(os.path.join(ROOT, 'scripts', 'build_match_center.py'), encoding='utf-8').read()
        self.assertIn("field_path.path('match_center.json', 'matches[].channel_state')", src)


if __name__ == '__main__':
    unittest.main()
