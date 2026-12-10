"""A reader asks one place which competition a match row carries.

2026-12-10: the published files split in two - eight carried `competition_ar` and nine carried `competition` - so
whichever name a reader picked, a whole camp of files read empty. Every writer now publishes both with the same
value; this is the read side, so a reader stops choosing. `competition_ar` wins when the two disagree, and the
disagreement is written on the row instead of being resolved silently.

Measured on the published files at 2026-12-10 07:06Z: 0 rows carry both names, so the precedence rule has no live
case yet. These tests are its only coverage, and the first row that carries two names is its first real test.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import competition_display as C  # noqa: E402


class OneReaderOneName(unittest.TestCase):

    def test_a_row_that_carries_only_the_canonical_name_reads_it(self):
        self.assertEqual(C.competition_of({'competition_ar': 'الدوري المصري'}), 'الدوري المصري')

    def test_a_row_that_carries_only_the_plain_name_reads_it(self):
        self.assertEqual(C.competition_of({'competition': 'الدوري المصري'}), 'الدوري المصري')

    def test_the_canonical_name_wins_when_the_two_disagree(self):
        row = {'competition_ar': 'الدوري المصري', 'competition': 'الدورى المصرى'}
        self.assertEqual(C.competition_of(row), 'الدوري المصري')

    def test_a_disagreement_is_written_on_the_row_with_both_values(self):
        row = {'competition_ar': 'الدوري المصري', 'competition': 'الدورى المصرى'}
        C.competition_of(row)
        self.assertEqual(row['competition_names_disagree'],
                         {'competition_ar': 'الدوري المصري', 'competition': 'الدورى المصرى'})

    def test_two_names_that_agree_are_not_a_disagreement(self):
        row = {'competition_ar': 'الدوري المصري', 'competition': 'الدوري المصري'}
        self.assertEqual(C.competition_of(row), 'الدوري المصري')
        self.assertNotIn('competition_names_disagree', row)

    def test_a_row_with_neither_name_reads_empty(self):
        self.assertEqual(C.competition_of({}), '')
        self.assertEqual(C.competition_of({'competition': '   '}), '')
        self.assertEqual(C.competition_of(None), '')

    def test_a_value_that_is_not_a_string_is_not_read_as_a_name(self):
        self.assertEqual(C.competition_of({'competition_ar': 17, 'competition': 'الدوري المصري'}),
                         'الدوري المصري')


if __name__ == '__main__':
    unittest.main()
