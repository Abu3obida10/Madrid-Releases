"""A document the app shows with no referee says which of three things is true, never nothing.

Owner 2026-12-12 (parent): 26 of the 62 fixtures inside 72 hours had an Arabic referee in match_center.json and a
details document with `absent.referee` null. The block was skipped because it still held a Latin name read off a
banned host - a value that cannot be published, and therefore not a value that silences the absence.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

import build_match_details_feed as B  # noqa: E402


class TheAbsenceIsNamed(unittest.TestCase):
    def test_a_banned_latin_name_is_not_a_referee(self):
        doc = {'referee': {'name_ar': None, 'name_latin': 'Simon Hooper',
                           'provenance': {'name_latin': {'source_url': 'not_permitted_source'}}},
               'coverage': {'referee': {'state': 'present', 'sources': [{'source': 'filgoal'}]}}}
        self.assertEqual(1, B.say_why_a_referee_block_is_missing(doc))
        self.assertEqual('source_read_none_named_one', doc['absent']['referee'])

    def test_a_source_never_read_says_so(self):
        doc = {'referee': None, 'coverage': {'referee': {'state': 'checked_absent',
                                                         'sources': [{'source': 'filgoal'}],
                                                         'not_read': ['ysscores match page']}}}
        self.assertEqual(1, B.say_why_a_referee_block_is_missing(doc))
        self.assertEqual('source_not_read', doc['absent']['referee'])

    def test_no_coverage_at_all_is_not_read_not_checked(self):
        doc = {'referee': None}
        self.assertEqual(1, B.say_why_a_referee_block_is_missing(doc))
        self.assertEqual('source_not_read', doc['absent']['referee'])

    def test_a_permitted_latin_name_keeps_the_block_and_no_absence(self):
        doc = {'referee': {'name_ar': None, 'name_latin': 'Craig Pawson',
                           'provenance': {'name_latin': {'source_url': 'https://www.filgoal.com/x'}}}}
        self.assertEqual(0, B.say_why_a_referee_block_is_missing(doc))
        self.assertNotIn('referee', doc.get('absent') or {})

    def test_an_arabic_name_is_the_answer(self):
        doc = {'referee': {'name_ar': 'كريج باوسون'}}
        self.assertEqual(0, B.say_why_a_referee_block_is_missing(doc))

    def test_a_reason_already_on_the_document_is_never_overwritten(self):
        doc = {'referee': None, 'absent': {'referee': 'probed_empty'},
               'coverage': {'referee': {'not_read': ['x']}}}
        self.assertEqual(0, B.say_why_a_referee_block_is_missing(doc))
        self.assertEqual('probed_empty', doc['absent']['referee'])


if __name__ == '__main__':
    unittest.main()
