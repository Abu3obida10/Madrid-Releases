"""A row that gains a field did not learn anything; a row whose number moved did.

Run from the repository root:  python3 scripts/tests/test_row_change.py
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

import row_change as R  # noqa: E402


class ChangeKindTest(unittest.TestCase):

    def test_identical_rows_are_no_change(self):
        row = {'score_home': 2, 'score_away': 1}
        self.assertIsNone(R.change_kind(dict(row), dict(row)))

    def test_a_score_that_moved_is_a_value_change(self):
        self.assertEqual(R.VALUE, R.change_kind({'score_home': 1}, {'score_home': 2}))

    def test_a_field_that_appeared_is_a_schema_change(self):
        self.assertEqual(R.SCHEMA, R.change_kind({'score_home': 1}, {'score_home': 1, 'name_missing_reason': None}))

    def test_a_field_that_disappeared_is_a_schema_change(self):
        self.assertEqual(R.SCHEMA, R.change_kind({'score_home': 1, 'old': 1}, {'score_home': 1}))

    def test_a_field_whose_value_became_null_is_a_value_change(self):
        self.assertEqual(R.VALUE, R.change_kind({'minute': '45'}, {'minute': None}))

    def test_both_at_once_is_both(self):
        self.assertEqual(R.BOTH, R.change_kind({'a': 1}, {'a': 2, 'b': 3}))

    def test_a_whole_file_gaining_one_field_is_not_223_value_changes(self):
        # the shape of the 2026-12-11 passes: every row identical in value, one new key on all of them
        rows = [{'score_home': h, 'status': 'finished'} for h in range(5)]
        kinds = [R.change_kind(dict(r), dict(r, schema_field=1)) for r in rows]
        self.assertEqual([R.SCHEMA] * 5, kinds)

    def test_a_missing_side_is_a_value_change(self):
        self.assertEqual(R.VALUE, R.change_kind(None, {'a': 1}))
        self.assertEqual(R.VALUE, R.change_kind({'a': 1}, None))


if __name__ == '__main__':
    unittest.main(verbosity=2)
