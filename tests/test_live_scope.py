"""match_live publishes the matches the app shows, and nothing else - and keeps the rows it never looked at.

2026-12-15 (parent 16:45 Cairo): the second half of that sentence is new. The content guard refused the mirror's commit
six times because the rebuild held 194 rows against origin/main's 196 and named the two it would delete:
2026-12-15|12:20|ys:1017726|ys:1017737 and 2026-12-15|12:30|ys:582823|ys:150413. Both are finished fixtures the centre
no longer lists, and the run never read either of them - a run that did not look at a row has no standing to drop it.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

import live_scope as S  # noqa: E402

TWO_FINISHED = '2026-12-15|12:20|ys:1017726|ys:1017737'
TWO_FINISHED_2 = '2026-12-15|12:30|ys:582823|ys:150413'


def _live(*keys):
    return {'rows': [{'match_key': k} for k in keys]}


class ScopeTest(unittest.TestCase):

    def test_rows_outside_the_centre_are_dropped_when_the_run_read_them(self):
        live = _live('a', 'b', 'c')
        centre = [{'match_key': 'a'}, {'match_key': 'c'}]
        self.assertEqual((2, 0, 0, 0, 1), S.drop_out_of_scope(live, centre, read_keys={'a', 'b', 'c'}))
        self.assertEqual(['a', 'c'], [r['match_key'] for r in live['rows']])

    def test_a_row_the_centre_does_not_carry_is_not_published(self):
        live = _live('x')
        self.assertEqual((0, 0, 0, 0, 1), S.drop_out_of_scope(live, [{'match_key': 'a'}], read_keys={'x'}))
        self.assertEqual([], live['rows'])

    def test_an_empty_centre_leaves_the_file_alone(self):
        live = _live('a', 'b')
        self.assertIsNone(S.drop_out_of_scope(live, []))

    def test_a_row_this_run_never_read_is_carried_whatever_the_scope_says(self):
        live = _live('a', TWO_FINISHED, TWO_FINISHED_2)
        self.assertEqual((1, 0, 2, 0, 0), S.drop_out_of_scope(live, [{'match_key': 'a'}], read_keys={'a'}))
        self.assertEqual(['a', TWO_FINISHED, TWO_FINISHED_2], [r['match_key'] for r in live['rows']])

    def test_the_two_rows_the_guard_named_survive_a_run_that_did_not_read_them(self):
        live = _live(TWO_FINISHED, TWO_FINISHED_2, 'today|20:00|ys:1|ys:2')
        kept_in, _up, unread, in_window, dropped = S.drop_out_of_scope(
            live, [{'match_key': 'today|20:00|ys:1|ys:2'}], read_keys={'today|20:00|ys:1|ys:2'})
        self.assertEqual((1, 0, 2, 0, 0), (kept_in, _up, unread, in_window, dropped))
        keys = [r['match_key'] for r in live['rows']]
        self.assertIn(TWO_FINISHED, keys)
        self.assertIn(TWO_FINISHED_2, keys)

    def test_a_read_row_out_of_scope_is_still_dropped(self):
        live = _live('a', 'b')
        self.assertEqual((1, 0, 0, 0, 1), S.drop_out_of_scope(live, [{'match_key': 'a'}], read_keys={'a', 'b'}))
        self.assertEqual(['a'], [r['match_key'] for r in live['rows']])
