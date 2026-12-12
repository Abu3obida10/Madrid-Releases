"""A read that failed is a coverage statement, not a value the build threw away.

Owner 2026-12-12 (parent): «read_failed تروح على not_read_this_cycle (أو حالة تالتة اسمها read_error) مش missing.
و missing تفضل للحالة الوحيدة اللي المصدر فيها اتقرا فعلًا ورد إنه مش عنده. الاسم لازم يوصف اللي اتقاس.»

Measured on the served index at 2026-12-12T00:48:28Z: `coverage_counts.referee.missing` was 1, and the reason was
`read_failed (365, TimeoutError: The read operation timed out): the 365 game for this fixture could not be read this
cycle, so no source states it`. `missing` is the only one of the four states that reads as a defect of ours, so the
file said the source had no referee while the truth was that we could not reach it.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import build_match_details_feed as F

TIMEOUT = ('read_failed (365, TimeoutError: The read operation timed out): the 365 game for this fixture could '
           'not be read this cycle, so no source states it')


class AFailedReadIsAReadAct(unittest.TestCase):
    def test_a_timed_out_read_is_not_a_missing_value(self):
        self.assertEqual(F.field_state(False, TIMEOUT), 'not_probed')

    def test_the_token_is_the_word_before_the_parenthesis(self):
        self.assertIn('read_failed', F.READ_ACT_TOKENS)

    def test_a_value_the_build_threw_away_stays_missing(self):
        self.assertEqual(F.field_state(False, 'a goal list that contradicts the score'), 'missing')

    def test_a_source_that_answered_no_is_still_checked_absent(self):
        self.assertEqual(F.field_state(False, 'no_source'), 'checked_absent')
        self.assertEqual(F.field_state(False, 'probed_empty'), 'checked_absent')

    def test_a_reason_with_a_parenthesis_keeps_its_own_state(self):
        self.assertEqual(F.field_state(False, 'goals_missing (2-1 read, 1-1 published): the list is not published'),
                         'checked_absent')

    def test_a_present_value_is_present_whatever_the_reason_says(self):
        self.assertEqual(F.field_state(True, TIMEOUT), 'present')


class TheCounterSaysWhatItCounts(unittest.TestCase):
    def test_a_row_whose_only_reason_is_a_failed_read_does_not_raise_missing(self):
        rows = {'k': {'coverage': {'referee': F.field_state(False, TIMEOUT)},
                      'absent': {'referee': TIMEOUT}}}
        counts = F.coverage_counts(rows)
        self.assertEqual(counts['referee']['missing'], 0)
        self.assertEqual(counts['referee']['not_probed'], 1)
        reasons, missing = F.coverage_reason_maps(rows, counts)
        # the sentence is a read act, so it is not filed under either of the two answer maps: `not_probed` rows are
        # counted with the other read acts, and nothing is left in `missing` for a reader to chase
        self.assertEqual(missing['referee'], {})
        self.assertNotIn(TIMEOUT, reasons['referee'])


if __name__ == '__main__':
    unittest.main()
