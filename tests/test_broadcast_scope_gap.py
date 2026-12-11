#!/usr/bin/env python3
"""A channel with no audience is a gap; a channel with no audience and no reason is a silent gap.

2026-12-11 (parent): 40 rows in the centre name a channel and carry a null broadcast_scope, and the channel record
itself carries no scope either. The two numbers are counted apart because merging them is how the bigger one stops
being read.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, 'scripts'))

import build_match_center as B  # noqa: E402


class TheGapAndTheSilence(unittest.TestCase):
    def test_a_channel_with_no_scope_and_no_reason_is_counted_apart(self):
        rows = [{'match_key': 'a', 'channel_ar': 'بي إن سبورت 4'},
                {'match_key': 'b', 'channel_ar': 'بي إن سبورت 1', 'broadcast_scope_absent': 'no_scope_recorded'},
                {'match_key': 'c', 'channel_ar': 'beIN', 'broadcast_scope': 'arabic'},
                {'match_key': 'd'}]
        got = B.broadcast_scope_gap_counts(rows)
        self.assertEqual(got['rows_looked_at'], 4)
        self.assertEqual(got['rows_with_a_channel'], 3)
        self.assertEqual(got['rows_without_scope'], 2)
        self.assertEqual(got['rows_without_scope_or_reason'], 1)
        self.assertEqual(got['silent_keys'], ['a'])

    def test_a_row_with_no_channel_is_not_a_gap(self):
        got = B.broadcast_scope_gap_counts([{'match_key': 'd'}])
        self.assertEqual((got['rows_with_a_channel'], got['rows_without_scope']), (0, 0))


if __name__ == '__main__':
    unittest.main()
