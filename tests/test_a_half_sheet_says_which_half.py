"""A fixture the app draws with one team's eleven says why the other team has none.

Owner 2026-12-12 (parent): measured on the served file at 13:12:45Z, 17 of 74 fixtures carried a null side. Sixteen of
them had both sides null with a written sentence; exactly one - Liverpool x Leeds - carried one side and
`reason_ar: None`. `xi_row_state` returned `('one_side', None)`: the state that is hardest to explain was the only one
that did not try.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

import build_expected_lineups as B  # noqa: E402


class AHalfSheetIsNamed(unittest.TestCase):
    def test_one_side_carries_a_sentence(self):
        state, reason = B.xi_row_state({'starters': [1]}, None, 'parsed', 'not_published')
        self.assertEqual('one_side', state)
        self.assertTrue(reason and reason.strip(), 'a one-sided fixture said nothing about the missing side')

    def test_the_sentence_names_which_half_is_missing(self):
        _state, reason = B.xi_row_state(None, {'starters': [1]}, 'not_published', 'parsed')
        self.assertIn('جهة واحدة', reason)

    def test_both_sides_carry_no_reason(self):
        self.assertEqual(('both', None), B.xi_row_state({'starters': [1]}, {'starters': [1]}, 'parsed', 'parsed'))

    def test_neither_side_still_says_the_lineup_has_not_come(self):
        state, reason = B.xi_row_state(None, None, 'not_published', 'not_published')
        self.assertEqual('none', state)
        self.assertTrue(reason and reason.strip())

    def test_a_zero_read_still_names_the_builder_not_the_source(self):
        state, reason = B.xi_row_state(None, None, B.XI_READ_ZERO, 'not_published')
        self.assertEqual(B.XI_READ_ZERO, state)
        self.assertEqual(B.READ_ZERO_AR, reason)


if __name__ == '__main__':
    unittest.main()
