#!/usr/bin/env python3
"""A count two sources answer differently is named as a count, and a shorter table is named as a length.

كأس مصر carries 15 scorers and 15 assists from ysscores while 365 answers 20 scorers and 9 assists. The nine is
not a disagreement about anyone's assists: 365 publishes a nine-row assists table beside its twenty-row scorers
table. These pin the two names, the rows staying as they were, and the status that stops saying `conflict` when no
row is contested.
"""
import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import build_competition_tables as tables  # noqa: E402


def doc_with(scorers=15, assists=15, status='ok', **extra):
    rec = {'status': status, 'scorers': [{}] * scorers, 'assists': [{}] * assists}
    rec.update(extra)
    return {'competitions': {'كأس مصر': rec}}


class MarkConflicts(unittest.TestCase):
    def run_with(self, mine_scorers, mine_assists, theirs_scorers, theirs_assists, **extra):
        doc = doc_with(mine_scorers, mine_assists, **extra)
        with mock.patch.object(tables, 'stats_365', return_value=({}, {}, 'https://example.invalid/553')), \
                mock.patch.object(tables, 'direct_rows',
                                  side_effect=[list(range(theirs_scorers)), list(range(theirs_assists))]):
            tables.mark_conflicts(doc)
        return doc['competitions']['كأس مصر']

    def test_a_count_that_differs_is_named_as_a_count_with_both_numbers(self):
        rec = self.run_with(15, 9, 20, 9)
        self.assertEqual(rec['count_disagreement']['scorers']['ours'], 15)
        self.assertEqual(rec['count_disagreement']['scorers']['theirs'], 20)
        self.assertEqual(rec['count_disagreement']['scorers']['source'], '365scores')

    def test_a_shorter_table_is_named_as_a_length_and_not_as_a_disagreement(self):
        rec = self.run_with(15, 15, 15, 9)
        self.assertNotIn('count_disagreement', rec)
        self.assertEqual(rec['table_length_differs']['assists']['ours'], 15)
        self.assertEqual(rec['table_length_differs']['assists']['theirs'], 9)

    def test_the_status_stops_saying_conflict_when_no_row_is_contested(self):
        rec = self.run_with(15, 15, 20, 9, status='conflict', conflict={'fields': ['scorers']})
        self.assertEqual(rec['status'], 'ok')
        self.assertNotIn('conflict', rec)

    def test_the_rows_published_are_the_ones_the_file_already_carried(self):
        rec = self.run_with(15, 15, 20, 9)
        self.assertEqual(len(rec['scorers']), 15)
        self.assertEqual(len(rec['assists']), 15)

    def test_equal_counts_write_neither_key(self):
        rec = self.run_with(20, 9, 20, 9)
        self.assertNotIn('count_disagreement', rec)
        self.assertNotIn('table_length_differs', rec)

    def test_a_row_conflict_is_left_alone(self):
        rec = self.run_with(15, 15, 20, 9, status='conflict',
                            conflict={'fields': ['scorers']}, conflict_rows=[{'player': 'x'}])
        self.assertEqual(rec['status'], 'conflict')
        self.assertIn('conflict', rec)


if __name__ == '__main__':
    unittest.main()
