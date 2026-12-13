#!/usr/bin/env python3
"""A row that contradicts its own read record is marked, and only a pattern of them stops the build.

2026-12-13 (parent): `refuse_an_absence_that_contradicts_the_attempt_record` raised on the first bad row, so two
fixtures on 27 and 29 December stopped the whole centre - every fixture off the screen for a row that is itself
the defect. A guard that halts the run over one row is the defect. The contradiction is written on the row now
(`absence_conflict`: what the absence says, what the read record says, when) and the build carries on; a run whose
count passes the budget still fails, so the guard watches the pattern instead of a single row.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_match_center as B  # noqa: E402


def bad_row(key='k', state='not_probed'):
    # the stadium side carries a state and no attempt, so only the referee side contradicts its record
    return {'match_key': key, 'stadium_ar': None, 'stadium_ar_absent': 'no_read_issued',
            'referee_ar': None, 'referee_ar_absent': state,
            'referee_ar_read_attempt': {'at': '2026-12-13T18:00:00Z', 'outcome': 'read', 'lane': '365'}}


class TheContradictionIsRecordedNotFatal(unittest.TestCase):
    def test_one_row_is_marked_and_the_build_carries_on(self):
        rows = [bad_row()]
        n = B.refuse_an_absence_that_contradicts_the_attempt_record(rows)
        self.assertEqual(n, 1)
        conflict = rows[0]['absence_conflicts'][0]
        self.assertIsNotNone(conflict)
        self.assertEqual(conflict['field'], 'referee_ar')
        self.assertEqual(conflict['absent_says'], 'not_probed')
        self.assertEqual(conflict['read_attempt_says']['outcome'], 'read')
        self.assertTrue(conflict['at'])

    def test_a_row_with_no_state_is_marked_too(self):
        rows = [{'match_key': 'k2', 'stadium_ar': None, 'referee_ar': None}]
        n = B.refuse_an_absence_that_contradicts_the_attempt_record(rows)
        self.assertEqual(n, 2, 'both empty cells have no state')
        self.assertIsNone(rows[0]['absence_conflicts'][0]['absent_says'])

    def test_a_pattern_past_the_budget_still_stops_the_run(self):
        rows = [bad_row('k%d' % i) for i in range(5)]
        with self.assertRaises(RuntimeError) as caught:
            B.refuse_an_absence_that_contradicts_the_attempt_record(rows, budget=2)
        self.assertIn('past the budget of 2', str(caught.exception))

    def test_a_clean_file_passes_and_marks_nothing(self):
        rows = [{'match_key': 'ok', 'stadium_ar': 'استاد', 'referee_ar': 'حكم'}]
        self.assertEqual(B.refuse_an_absence_that_contradicts_the_attempt_record(rows), 0)
        self.assertNotIn('absence_conflicts', rows[0])


if __name__ == '__main__':
    unittest.main()
