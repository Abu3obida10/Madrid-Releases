"""A run that stops at a time budget says how many rows it did not reach.

Owner 2026-12-13 (parent): `build_match_events.py` walks 293 candidates from the newest and stops at a 100 second
budget, so every run read the same head and the tail never moved while each run printed success. A cap that does not
say what is left is a permanent tail nobody can see.
"""
import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import build_match_events as b  # noqa: E402

NOW = dt.datetime(2026, 12, 13, 15, 0, tzinfo=dt.timezone.utc)


def cand(key):
    return {'match_key': key, 'kickoff_utc': '2026-12-13T12:00:00Z'}


class ACappedRunSaysHowMuchIsLeft(unittest.TestCase):
    def test_a_row_never_read_is_remaining(self):
        self.assertEqual(b.rows_still_due([cand('a')], {}, NOW, 24), 1)

    def test_a_row_read_inside_the_window_is_not_remaining(self):
        merged = {'a': {'read_at_utc': '2026-12-13T14:30:00Z'}}
        self.assertEqual(b.rows_still_due([cand('a')], merged, NOW, 24), 0)

    def test_a_row_read_outside_the_window_is_due_again(self):
        merged = {'a': {'read_at_utc': '2026-12-12T09:00:00Z'}}
        self.assertEqual(b.rows_still_due([cand('a')], merged, NOW, 24), 1)

    def test_the_count_is_taken_over_every_candidate_not_the_capped_list(self):
        cands = [cand('a'), cand('b'), cand('c')]
        merged = {'a': {'read_at_utc': '2026-12-13T14:59:00Z'}}
        self.assertEqual(b.rows_still_due(cands, merged, NOW, 24), 2)

    def test_an_unreadable_stamp_counts_as_remaining(self):
        merged = {'a': {'read_at_utc': 'not a date'}}
        self.assertEqual(b.rows_still_due([cand('a')], merged, NOW, 24), 1)

    def test_no_candidates_is_zero(self):
        self.assertEqual(b.rows_still_due([], {}, NOW, 24), 0)


if __name__ == '__main__':
    unittest.main()
