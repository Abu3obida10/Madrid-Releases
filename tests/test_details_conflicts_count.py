"""counts.conflicts describes the rows the index publishes, and nothing else.

A row can be built and then dropped from the index (a fixture with no previous row and nothing read for it), and a
total accumulated while the rows are built counts those entries too. The number published is the sum over the rows
the file carries, and what it leaves outside is published beside it as `conflicts_dropped` rather than folded in.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import build_match_details_feed as B


class PublishedConflicts(unittest.TestCase):
    def test_sums_the_rows_in_the_index(self):
        rows = {'a': {'conflicts': 2}, 'b': {'conflicts': 0}, 'c': {'conflicts': 1}}
        self.assertEqual(3, B.published_conflicts(rows))

    def test_a_row_that_never_reaches_the_index_is_not_counted(self):
        built = {'a': {'conflicts': 1}, 'dropped': {'conflicts': 4}}
        published = {k: v for k, v in built.items() if k != 'dropped'}
        self.assertEqual(1, B.published_conflicts(published))
        self.assertEqual(5, sum(int(r['conflicts']) for r in built.values()))

    def test_rows_with_no_conflict_key_count_zero(self):
        self.assertEqual(0, B.published_conflicts({'a': {}, 'b': {'conflicts': None}}))

    def test_an_empty_index_is_zero(self):
        self.assertEqual(0, B.published_conflicts({}))
        self.assertEqual(0, B.published_conflicts(None))


if __name__ == '__main__':
    unittest.main()
