"""Why a row left the centre is kept and extended, never regenerated from this cycle's inputs.

Owner 2026-12-11: a cycle at 22:11:46Z regenerated data/scope_dropped.json from its own inputs and lost the 135 rows
recorded at 11:07:25Z. stats_guard.py then reported "135 row(s) have no match_center row and no scope_dropped record
either" and match_stats did not publish for twelve cycles. The fourth test is the one that keeps the fix from becoming
the next defect: an unordered union rewrites the file every cycle with identical content.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_match_center  # noqa: E402


def row(key, at='2026-12-10T11:07:25Z'):
    return {'match_key': key, 'competition_ar': 'دوري', 'reason': 'out_of_scope_34', 'at_utc': at}


class TheRecordOfADroppedRowIsKept(unittest.TestCase):
    def test_a_cycle_whose_inputs_miss_a_recorded_row_keeps_the_row(self):
        prev = [row('a'), row('b')]
        self.assertEqual(build_match_center.merge_scope_dropped(prev, [row('c')], set()),
                         [row('a'), row('b'), row('c')])

    def test_a_row_that_came_back_to_the_centre_leaves_the_file(self):
        prev = [row('a'), row('b')]
        self.assertEqual(build_match_center.merge_scope_dropped(prev, [], {'a'}), [row('b')])

    def test_a_complete_cycle_leaves_the_file_as_it_was(self):
        prev = [row('a'), row('b')]
        self.assertEqual(build_match_center.merge_scope_dropped(prev, [row('a'), row('b')], set()), prev)

    def test_two_cycles_with_the_same_inputs_produce_the_same_bytes(self):
        prev = [row('b'), row('a')]
        first = json.dumps(build_match_center.merge_scope_dropped(prev, [row('c')], set()))
        second = json.dumps(build_match_center.merge_scope_dropped(list(reversed(prev)), [row('c')], set()))
        self.assertEqual(first, second)
