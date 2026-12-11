#!/usr/bin/env python3
"""A match whose start time no source published is counted, and so is the row that says nothing about it.

2026-12-11 (parent 18:05): 14 of 466 upcoming matches in the centre carry no kickoff_utc. They are not rows with a
missing field - they are matches nobody knows when they start, and the ordering, the alerts and the live board all
wait on that number. The centre had no counter for it, so the number could only be found by opening the file and
counting by hand.

Two numbers, never one: rows with no time, and rows with no time that also write no reason. A row that has no time
and explains why is answering; a row that has no time and says nothing is the defect. Merging them puts the second
inside the first and the first stops being read.
"""
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, 'scripts'))

import build_match_center as B  # noqa: E402

CENTRE = os.path.join(HERE, 'match_center.json')


class TheCounter(unittest.TestCase):
    def test_it_counts_the_rows_with_no_time_and_names_them(self):
        rows = [
            {'match_key': 'a', 'kickoff_utc': '2027-01-01T15:00:00Z'},
            {'match_key': 'b', 'kickoff_state': 'not_announced', 'kickoff_reason_ar': 'الليغا ما أعلنتش'},
            {'match_key': 'c', 'kickoff_state': 'not_announced'},
        ]
        got = B.matches_without_kickoff_counts(rows)
        self.assertEqual(got['count'], 2)
        self.assertEqual(got['keys'], ['b', 'c'])
        self.assertEqual(got['by_state'], {'not_announced': 2})

    def test_a_row_with_no_time_and_no_reason_is_counted_apart(self):
        rows = [{'match_key': 'b', 'kickoff_reason_ar': 'سبب'}, {'match_key': 'c'}]
        got = B.matches_without_kickoff_counts(rows)
        self.assertEqual(got['count'], 2)
        self.assertEqual(got['rows_without_reason'], ['c'])

    def test_a_row_with_a_time_is_never_counted(self):
        got = B.matches_without_kickoff_counts([{'match_key': 'a', 'kickoff_utc': '2027-01-01T15:00:00Z',
                                                 'kickoff_state': 'not_announced'}])
        self.assertEqual(got['count'], 0)
        self.assertEqual(got['rows_without_reason'], [])

    def test_the_published_file_agrees_with_a_recount(self):
        """When the counter is in the published file, it has to be the number the rows give."""
        if not os.path.exists(CENTRE):
            self.skipTest('no match_center.json')
        doc = json.load(open(CENTRE))
        if 'matches_without_kickoff' not in doc:
            self.skipTest('the centre has not been rebuilt since the counter was added')
        got = B.matches_without_kickoff_counts(doc.get('matches') or [])
        self.assertEqual(doc['matches_without_kickoff']['count'], got['count'])
        self.assertEqual(doc['matches_without_kickoff']['rows_without_reason'], got['rows_without_reason'])


if __name__ == '__main__':
    unittest.main()
