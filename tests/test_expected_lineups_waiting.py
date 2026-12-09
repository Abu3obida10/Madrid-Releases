#!/usr/bin/env python3
"""`none` was one field for two worlds: a wait, and a competition the source does not carry.

Owner 2026-12-09 13:23 Cairo (parent): `waiting` is true only if (a) kickoff is still ahead AND (b) the competition has
been read before, meaning another fixture of the same competition in the same file carries an XI. One alone is false.
The sentence follows the field.
"""
import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

import build_expected_lineups as b  # noqa: E402

NOW = dt.datetime(2026, 12, 9, 12, 0, tzinfo=dt.timezone.utc)


def row(state, comp, ko, reason=None):
    return {'state': state, 'competition_ar': comp, 'kickoff_utc': ko, 'reason_ar': reason}


class Waiting(unittest.TestCase):
    def run_rows(self, rows):
        out = b.mark_waiting(rows, NOW)
        return rows, out

    def test_ahead_and_competition_seen_is_a_wait_with_the_waiting_sentence(self):
        rows, out = self.run_rows([row('both', 'ليغا', '2026-12-09T18:00:00Z'),
                                   row('none', 'ليغا', '2026-12-09T20:00:00Z', b.NO_XI_AR)])
        self.assertIs(rows[1]['waiting'], True)
        self.assertIsNone(rows[1]['waiting_why'])
        self.assertEqual(rows[1]['reason_ar'], b.WAITING_AR)
        self.assertEqual(out, {'waiting': 1, 'not_waiting': 0})

    def test_one_side_counts_as_the_competition_being_read(self):
        rows, _ = self.run_rows([row('one_side', 'ليغا', '2026-12-09T18:00:00Z'),
                                 row('none', 'ليغا', '2026-12-09T20:00:00Z', b.NO_XI_AR)])
        self.assertIs(rows[1]['waiting'], True)

    def test_a_competition_with_no_xi_anywhere_in_the_file_is_not_a_wait(self):
        rows, _ = self.run_rows([row('both', 'ليغا', '2026-12-09T18:00:00Z'),
                                 row('none', 'الدوري العراقي', '2026-12-09T20:00:00Z', b.NO_XI_AR)])
        self.assertIs(rows[1]['waiting'], False)
        self.assertEqual(rows[1]['waiting_why'], 'competition_has_no_xi_in_file')
        # Owner 2026-12-09 19:35: no registry row is passed here, so this competition is "not checked" - the label
        # says what we measured, and we measured nothing about this competition.
        self.assertEqual(rows[1]['reason_ar'], b.NOT_MEASURED_AR)

    def test_a_kickoff_already_gone_is_not_a_wait_even_in_a_covered_competition(self):
        rows, _ = self.run_rows([row('both', 'ليغا', '2026-12-09T18:00:00Z'),
                                 row('none', 'ليغا', '2026-12-09T11:00:00Z', b.NO_XI_AR)])
        self.assertIs(rows[1]['waiting'], False)
        self.assertEqual(rows[1]['waiting_why'], 'kickoff_passed')
        self.assertEqual(rows[1]['reason_ar'], b.NOT_MEASURED_AR)

    def test_both_conditions_failing_names_the_kickoff_first_and_is_false(self):
        rows, _ = self.run_rows([row('none', 'الدوري العراقي', '2026-12-09T11:00:00Z', b.NO_XI_AR)])
        self.assertIs(rows[0]['waiting'], False)

    def test_an_unreadable_kickoff_or_missing_competition_is_false_with_its_own_reason(self):
        rows, _ = self.run_rows([row('both', 'ليغا', '2026-12-09T18:00:00Z'),
                                 row('none', 'ليغا', None, b.NO_XI_AR),
                                 row('none', None, '2026-12-09T20:00:00Z', b.NO_XI_AR)])
        self.assertEqual(rows[1]['waiting_why'], 'kickoff_unreadable')
        self.assertEqual(rows[2]['waiting_why'], 'competition_unknown')
        self.assertFalse(rows[1]['waiting'] or rows[2]['waiting'])

    def test_a_none_row_alone_cannot_vouch_for_its_own_competition(self):
        rows, _ = self.run_rows([row('none', 'ليغا', '2026-12-09T20:00:00Z', b.NO_XI_AR),
                                 row('none', 'ليغا', '2026-12-09T21:00:00Z', b.NO_XI_AR)])
        self.assertFalse(rows[0]['waiting'] or rows[1]['waiting'])

    def test_other_states_are_untouched(self):
        rows, out = self.run_rows([row('both', 'ليغا', '2026-12-09T18:00:00Z'),
                                   row('not_mapped', 'ليغا', '2026-12-09T20:00:00Z', 'x'),
                                   row('read_zero', 'ليغا', '2026-12-09T20:00:00Z', b.READ_ZERO_AR)])
        for r in rows:
            self.assertNotIn('waiting', r)
        self.assertEqual(out, {'waiting': 0, 'not_waiting': 0})

    def test_the_text_never_says_waiting_when_the_field_is_false(self):
        rows, _ = self.run_rows([row('both', 'ليغا', '2026-12-09T18:00:00Z'),
                                 row('none', 'ليغا', '2026-12-09T20:00:00Z', b.NO_XI_AR),
                                 row('none', 'آخر', '2026-12-09T20:00:00Z', b.NO_XI_AR),
                                 row('none', 'ليغا', '2026-12-09T09:00:00Z', b.NO_XI_AR)])
        for r in rows[1:]:
            self.assertEqual(r['reason_ar'] == b.WAITING_AR, r['waiting'])


if __name__ == '__main__':
    unittest.main()
