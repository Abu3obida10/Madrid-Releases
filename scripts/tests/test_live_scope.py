"""match_live publishes the matches the app shows, and nothing else."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import live_scope as S  # noqa: E402


def _live(*keys):
    return {'rows': [{'match_key': k} for k in keys]}


class ScopeTest(unittest.TestCase):

    def test_rows_outside_the_centre_are_dropped(self):
        live = _live('a', 'b', 'c')
        centre = [{'match_key': 'a'}, {'match_key': 'c'}]
        self.assertEqual((2, 1), S.drop_out_of_scope(live, centre))
        self.assertEqual(['a', 'c'], [r['match_key'] for r in live['rows']])

    def test_a_row_the_centre_does_not_carry_is_not_published(self):
        live = _live('x')
        self.assertEqual((0, 1), S.drop_out_of_scope(live, [{'match_key': 'a'}]))
        self.assertEqual([], live['rows'])

    def test_an_empty_centre_leaves_the_file_alone(self):
        live = _live('a', 'b')
        self.assertIsNone(S.drop_out_of_scope(live, []))
        self.assertEqual(2, len(live['rows']))

    def test_an_unreadable_centre_leaves_the_file_alone(self):
        live = _live('a')
        self.assertIsNone(S.drop_out_of_scope(live, None))
        self.assertEqual(1, len(live['rows']))

    def test_centre_rows_without_a_key_do_not_count_as_scope(self):
        live = _live('a')
        self.assertIsNone(S.drop_out_of_scope(live, [{'home_ar': 'x'}]))


if __name__ == '__main__':
    unittest.main()
