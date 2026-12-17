#!/usr/bin/env python3
"""A value the guard refuses is dropped, counted and announced - and the row says it is missing a credit.

Owner 2026-12-17 (parent 21:52 Cairo): the dropped-values file publishes, so it needs a reader and a counter: how many
values this run refused, the running total, the field names. The closing guard is zero new refusals in a clean run, and
a row that lost a value is published as missing a credit, not as healthy.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import derived_fields as D
import guard_no_new_refused_derived_values as G

STUCK = [('2026-12-17|17:30|ys:2529|ys:150414', 'commentator_provenance.said_by', 'pairs[].commentator_source',
          'commentators lane', 'the credit and the pair are one fact')]


class TheValueLeavesAndTheRowSaysSo(unittest.TestCase):
    def test_the_value_is_dropped_the_row_stays_and_says_it_is_missing_a_credit(self):
        doc = {'matches': [{'match_key': '2026-12-17|17:30|ys:2529|ys:150414',
                            'commentator_ar': 'خالد المديفر',
                            'derived_stale': True, 'derived_stale_fields': ['commentator_provenance.said_by'],
                            'commentator_provenance': {'said_by': 'commentators lane', 'source_kind': 'match_page'}}]}
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, 'dropped.json')
            n = D.drop_refused(doc, STUCK, recorded={}, path=path)
            self.assertEqual(n, 1)
            row = doc['matches'][0]
            self.assertNotIn('said_by', row['commentator_provenance'])
            self.assertEqual(row['commentator_provenance']['said_by_absent'], 'refused_value_dropped')
            self.assertEqual(row['derived_dropped']['reason'], 'refused_value_dropped')
            self.assertNotIn('derived_stale', row)
            with open(path, encoding='utf-8') as fh:
                out = json.load(fh)
            self.assertEqual(out['count'], 1)
            self.assertEqual(out['total'], 1)
            self.assertEqual(out['fields'], ['commentator_provenance.said_by'])

    def test_the_total_is_cumulative_across_builds(self):
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, 'dropped.json')
            doc = {'matches': [{'match_key': 'k', 'commentator_provenance': {'said_by': 'x'}}]}
            stuck = [('k', 'commentator_provenance.said_by', 'stamp', 'x', 'why')]
            D.drop_refused(doc, stuck, recorded={}, path=path)
            doc2 = {'matches': [{'match_key': 'k2', 'commentator_provenance': {'said_by': 'y'}}]}
            stuck2 = [('k2', 'commentator_provenance.said_by', 'stamp', 'y', 'why')]
            D.drop_refused(doc2, stuck2, recorded={}, path=path)
            with open(path, encoding='utf-8') as fh:
                out = json.load(fh)
            self.assertEqual(out['count'], 1)
            self.assertEqual(out['total'], 2)
            self.assertEqual(out['builds'], 2)

    def test_a_known_field_keeps_its_mark_and_is_not_dropped(self):
        doc = {'matches': [{'match_key': 'k', 'commentator_provenance': {'said_by': 'x'}}]}
        recorded = {'known': {'commentator_provenance.said_by': {'rows': ['k']}}}
        with tempfile.TemporaryDirectory() as td:
            self.assertEqual(D.drop_refused(doc, [('k', 'commentator_provenance.said_by', 's', 'x', 'w')],
                                            recorded=recorded, path=os.path.join(td, 'd.json')), 0)
        self.assertEqual(doc['matches'][0]['commentator_provenance']['said_by'], 'x')


class TheGuardSaysItFirst(unittest.TestCase):
    def test_a_clean_build_passes_and_reports_zero(self):
        this_run, total, fields, line, code = G.verdict({'derived_refused': {'this_run': 0, 'total': 3}}, {})
        self.assertEqual((this_run, total, code), (0, 3, 0))
        self.assertIn('0 value(s)', line)

    def test_a_new_refusal_fails_the_run_on_its_first_line(self):
        this_run, total, fields, line, code = G.verdict(
            {'derived_refused': {'this_run': 2, 'total': 5, 'fields': ['commentator_provenance.said_by']}}, {})
        self.assertEqual((this_run, total, code), (2, 5, 1))
        self.assertIn('2 value(s) refused and dropped', line)
        self.assertIn('commentator_provenance.said_by', line)

    def test_no_file_at_all_is_zero_and_not_unknown(self):
        _r, total, _f, line, code = G.verdict({}, {})
        self.assertEqual((total, code), (0, 0))
        self.assertIn('running total 0', line)


if __name__ == '__main__':
    unittest.main()
