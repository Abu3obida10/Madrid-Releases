"""A build that thins the table names every value it loses, not how many.

The lane froze for 35 hours on `non-null values: 9746 -> 9657 (-89)`. The number was true and useless: nothing in
the log named a value, a row or a table, so the only way to learn what went was to diff two builds by hand.
`dropped_values` walks the old and new documents and returns each loss with its league, its row and its field, and
`explain_drop` says why or says it cannot.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

import build_match_table as B  # noqa: E402


def table(league_id, name_ar, rows, **extra):
    t = {'league_id': league_id, 'league_name_ar': name_ar, 'rows': rows, 'state': 'ok'}
    t.update(extra)
    return t


class EveryLossIsNamed(unittest.TestCase):
    def test_a_value_that_goes_null_names_its_row_and_its_field(self):
        before = {'tables': [table(1, 'الدوري المصري', [{'rank': 1, 'name_ar': 'الأهلي', 'crest': 'a.png', 'points': 40}])]}
        after = {'tables': [table(1, 'الدوري المصري', [{'rank': 1, 'name_ar': 'الأهلي', 'crest': None, 'points': 40}])]}
        losses = B.dropped_values(before, after)
        self.assertEqual(1, len(losses))
        self.assertEqual('crest', losses[0]['field'])
        self.assertEqual('الأهلي', losses[0]['row'])
        self.assertEqual('الدوري المصري', losses[0]['league_name'])
        self.assertEqual('a.png', losses[0]['was'])

    def test_a_row_that_disappears_names_every_value_it_carried(self):
        before = {'tables': [table(1, 'الدوري المصري', [
            {'rank': 1, 'name_ar': 'الأهلي', 'points': 40, 'won': 12},
            {'rank': 2, 'name_ar': 'الزمالك', 'points': 38, 'won': 11}])]}
        after = {'tables': [table(1, 'الدوري المصري', [{'rank': 1, 'name_ar': 'الأهلي', 'points': 40, 'won': 12}])]}
        losses = B.dropped_values(before, after)
        # every value on the row, not one line per row: rank, name_ar, points, won
        self.assertEqual({'rank', 'name_ar', 'points', 'won'}, {d['field'] for d in losses})
        self.assertEqual({'الزمالك'}, {d['row'] for d in losses})

    def test_a_value_that_stays_put_is_not_a_loss(self):
        doc = {'tables': [table(1, 'الدوري المصري', [{'rank': 1, 'name_ar': 'الأهلي', 'points': 40}])]}
        self.assertEqual([], B.dropped_values(doc, doc))

    def test_a_row_dropped_for_having_no_arabic_name_is_explained(self):
        before = {'tables': [table(1, 'دوري أبطال أوروبا', [{'rank': 1, 'name_ar': 'ريال مدريد', 'points': 9}])]}
        after = {'tables': [table(1, 'دوري أبطال أوروبا', [], dropped_no_arabic=1)]}
        losses = B.dropped_values(before, after)
        self.assertEqual({'rank', 'name_ar', 'points'}, {d['field'] for d in losses})
        for d in losses:
            self.assertIn('no Arabic name', B.explain_drop(d, after, before))

    def test_a_row_that_vanishes_with_no_recorded_reason_gets_none(self):
        before = {'tables': [table(1, 'الدوري المصري', [{'rank': 1, 'name_ar': 'الأهلي', 'points': 40}])]}
        after = {'tables': [table(1, 'الدوري المصري', [])]}
        losses = B.dropped_values(before, after)
        self.assertEqual({'rank', 'name_ar', 'points'}, {d['field'] for d in losses})
        for d in losses:
            self.assertIsNone(B.explain_drop(d, after, before))

    def test_the_count_it_prints_is_the_number_of_values_not_of_rows(self):
        before = {'tables': [table(1, 'الدوري المصري', [
            {'rank': 1, 'name_ar': 'الأهلي', 'points': 40, 'won': 12, 'lost': 3}])]}
        after = {'tables': [table(1, 'الدوري المصري', [{'rank': 1, 'name_ar': 'الأهلي'}])]}
        self.assertEqual(3, len(B.dropped_values(before, after)))


if __name__ == '__main__':
    unittest.main()
