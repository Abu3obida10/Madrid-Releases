#!/usr/bin/env python3
"""A row that states no reason for a block takes the one its own document states, and the summary counts it.

Owner 2026-12-15 11:20 Cairo (parent): 118 referee blocks published as `missing` with "no written reason" on the
09:11Z index, while 89 of their own documents on disk said `not_published` (86) or the Latin-only sentence (3). Two
defects sat behind one number:

  - the only pass that carries a reason from a document onto an index row runs inside the funnel, so a document this
    build did not rebuild keeps its reason on disk while its row says nothing;
  - `coverage_missing_reasons` was summed from the rows at line 11885, before the funnel at 12400, so a reason the
    funnel stated never reached the count a reader sees.

These cases pin the rules:

  - a blank field takes the reason its document states, field by field, and nothing else;
  - a row that states its own reason keeps it, even when the document says something else;
  - a document that states nothing leaves the row saying "no written reason", so the defect stays visible;
  - a block the row reports as `present` is not given a reason it does not need;
  - the summary is summed from the rows that are written, not from the rows as they stood before the funnel.
"""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_match_details_feed as bf  # noqa: E402

NOT_PUBLISHED = 'not_published'
NO_WRITTEN_REASON = 'no written reason'


def write_doc(tmp, absent):
    path = os.path.join(tmp, 'doc.json')
    with open(path, 'w', encoding='utf-8') as f:
        json.dump({'match_key': 'k', 'absent': absent}, f)
    return path


def row_for(path, coverage, absent=None):
    return {'match_key': 'k', 'file': path, 'coverage': coverage, 'absent': dict(absent or {})}


class ABlankFieldTakesTheReasonItsDocumentStates(unittest.TestCase):
    def test_a_row_takes_the_reason_its_own_document_states(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_doc(tmp, {'referee': NOT_PUBLISHED})
            rows = {'k': row_for(path, {'referee': 'missing'})}
            self.assertEqual(1, bf.an_index_row_takes_the_reason_its_document_states(rows))
            self.assertEqual(NOT_PUBLISHED, rows['k']['absent']['referee'])

    def test_the_summary_then_counts_the_stated_reason_and_not_the_blank(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_doc(tmp, {'referee': NOT_PUBLISHED})
            rows = {'k': row_for(path, {'referee': 'missing'})}
            bf.an_index_row_takes_the_reason_its_document_states(rows)
            _absent, missing = bf.coverage_reason_maps(rows, {'referee': 1})
            self.assertEqual({NOT_PUBLISHED: 1}, missing['referee'])
            self.assertNotIn(NO_WRITTEN_REASON, missing['referee'])

    def test_every_field_the_row_reports_is_filled_not_only_the_referee(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_doc(tmp, {'referee': NOT_PUBLISHED, 'venue': 'not_stated'})
            rows = {'k': row_for(path, {'referee': 'missing', 'venue': 'missing'})}
            self.assertEqual(2, bf.an_index_row_takes_the_reason_its_document_states(rows))
            self.assertEqual('not_stated', rows['k']['absent']['venue'])


class ARowKeepsWhatItSays(unittest.TestCase):
    def test_a_row_that_states_its_own_reason_keeps_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_doc(tmp, {'referee': NOT_PUBLISHED})
            rows = {'k': row_for(path, {'referee': 'missing'}, {'referee': 'source_wrong_match'})}
            self.assertEqual(0, bf.an_index_row_takes_the_reason_its_document_states(rows))
            self.assertEqual('source_wrong_match', rows['k']['absent']['referee'])

    def test_a_document_that_states_nothing_leaves_the_row_saying_no_written_reason(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_doc(tmp, {})
            rows = {'k': row_for(path, {'referee': 'missing'})}
            self.assertEqual(0, bf.an_index_row_takes_the_reason_its_document_states(rows))
            self.assertEqual({}, rows['k']['absent'])
            _absent, missing = bf.coverage_reason_maps(rows, {'referee': 1})
            self.assertEqual({NO_WRITTEN_REASON: 1}, missing['referee'])

    def test_a_row_whose_document_is_not_on_disk_is_left_alone(self):
        rows = {'k': row_for('/nonexistent/nowhere.json', {'referee': 'missing'})}
        self.assertEqual(0, bf.an_index_row_takes_the_reason_its_document_states(rows))
        self.assertEqual({}, rows['k']['absent'])

    def test_a_present_block_is_not_given_a_reason(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_doc(tmp, {'referee': NOT_PUBLISHED})
            rows = {'k': row_for(path, {'referee': 'present'})}
            self.assertEqual(0, bf.an_index_row_takes_the_reason_its_document_states(rows))
            self.assertNotIn('referee', rows['k']['absent'])


class TheSummaryIsSummedFromTheRowsThatAreWritten(unittest.TestCase):
    def test_a_reason_stated_after_the_first_sum_reaches_the_published_maps(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_doc(tmp, {'referee': NOT_PUBLISHED})
            rows = {'k': row_for(path, {'referee': 'missing'})}
            index = {
                'coverage_absent_reasons': {'referee': {}},
                'coverage_missing_reasons': {'referee': {NO_WRITTEN_REASON: 1}},
                'coverage_read_act_reasons': {'referee': {}},
            }
            rows['k']['absent']['referee'] = NOT_PUBLISHED  # what the funnel states, after the first sum
            bf.refresh_the_coverage_reasons(index, rows, {'referee': 1})
            self.assertEqual({NOT_PUBLISHED: 1}, index['coverage_missing_reasons']['referee'])
            self.assertNotIn(NO_WRITTEN_REASON, json.dumps(index['coverage_missing_reasons']['referee']))

    def test_the_missing_count_equals_the_sum_of_its_reasons(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = write_doc(tmp, {'referee': NOT_PUBLISHED})
            rows = {
                'a': row_for(a, {'referee': 'missing'}),
                'b': {'match_key': 'b', 'file': '/nonexistent/x.json', 'coverage': {'referee': 'missing'},
                      'absent': {}},
            }
            bf.an_index_row_takes_the_reason_its_document_states(rows)
            index = {'coverage_absent_reasons': {}, 'coverage_missing_reasons': {},
                     'coverage_read_act_reasons': {}}
            bf.refresh_the_coverage_reasons(index, rows, {'referee': 2})
            summed = sum(index['coverage_missing_reasons']['referee'].values())
            self.assertEqual(2, summed)
            self.assertEqual({NOT_PUBLISHED: 1, NO_WRITTEN_REASON: 1},
                             index['coverage_missing_reasons']['referee'])


if __name__ == '__main__':
    unittest.main()
