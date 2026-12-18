"""A row that is missing is worse than a row that is empty, and it needs its own counter.

Owner 2026-12-18 (parent 15:07 Cairo). `stats_empty` and `stats_empty_unrecorded` both describe a row that is here
and holds nothing. Neither can see a finished match with no row at all. Measured on the served file at
2026-12-18T12:59:54Z: 478 rows, `stats_empty` 43, `stats_empty_unrecorded` 0 - and 6 of the centre's 464 finished
matches had no row, invisible to every counter in the file.

`matches_finished_without_a_row` is that counter. A centre that could not be read gives `None`, never 0.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import build_match_stats as B

CENTRE = [{'match_key': 'a', 'status': 'finished'},
          {'match_key': 'b', 'status': 'finished'},
          {'match_key': 'c', 'status': 'not_started'},
          {'match_key': 'd', 'status': 'live'}]


class AMissingRowIsCounted(unittest.TestCase):
    def test_two_finished_matches_with_no_row_are_two(self):
        self.assertEqual(B.finished_without_a_row([], CENTRE), 2)

    def test_a_row_that_is_here_is_not_counted_even_when_it_is_empty(self):
        # the row exists and carries no stats: that is stats_empty's job, not this counter's
        self.assertEqual(B.finished_without_a_row([{'match_key': 'a', 'stats': None},
                                                   {'match_key': 'b', 'stats': [{'x': 1}]}], CENTRE), 0)

    def test_a_match_that_has_not_finished_is_not_counted(self):
        self.assertEqual(B.finished_without_a_row([{'match_key': 'a'}, {'match_key': 'b'}], CENTRE), 0)

    def test_an_unreadable_centre_is_not_measured_not_zero(self):
        self.assertIsNone(B.finished_without_a_row([{'match_key': 'a'}], None))

    def test_the_counter_is_in_the_file_the_build_writes(self):
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts',
                               'build_match_stats.py'), encoding='utf-8') as fh:
            src = fh.read()
        self.assertIn("'matches_finished_without_a_row'", src)
        self.assertIn('finished_without_a_row(_shipping_rows', src)


if __name__ == '__main__':
    unittest.main()
