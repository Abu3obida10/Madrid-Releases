#!/usr/bin/env python3
"""`none` is a wait or it is not, and the row's own page read decides which.

the flag was decided by a fact about OUR FILE - does another fixture of the
same competition in the same file carry an XI - so a row whose own 365 page had been read and carried no starting XI
was published as `waiting: false` with «البطولة دي مااتفحصتش عند المصدر لسه». Measured on the published file of
2026-12-09T23:08Z: all 46 `none` rows carry a `game_365_id`, a per-row `checked_at` and `read_mode: live`, and
`xi_state: not_published` on both sides. The source was read, once per fixture. The measurement is on the row, so
the flag and the sentence follow the row: `checked_at` + `read_mode` + the kickoff.
"""
import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

import build_expected_lineups as b  # noqa: E402

NOW = dt.datetime(2026, 12, 9, 23, 39, tzinfo=dt.timezone.utc)
READ_AT = '2026-12-09T23:08:25.658169+00:00'          # 01:08 Cairo on 2026-12-10
READ_SENTENCE = b.READ_NO_XI_AR % '10/12 01:08'


def row(state, comp, ko, checked_at=READ_AT, read_mode='live', reason=None):
    return {'state': state, 'competition_ar': comp, 'kickoff_utc': ko, 'reason_ar': reason,
            'checked_at': checked_at, 'read_mode': read_mode,
            'xi_state': {'home': 'not_published', 'away': 'not_published'}}


class Waiting(unittest.TestCase):
    def run_rows(self, rows, measured=None):
        out = b.mark_waiting(rows, NOW, measured)
        return rows, out

    def test_a_read_page_with_no_xi_ahead_of_kickoff_is_a_wait(self):
        rows, out = self.run_rows([row('none', 'الدوري العراقي', '2026-12-10T12:00:00Z')])
        self.assertIs(rows[0]['waiting'], True)
        self.assertIsNone(rows[0]['waiting_why'])
        self.assertEqual(rows[0]['reason_ar'], READ_SENTENCE)
        self.assertEqual(out, {'waiting': 1, 'not_waiting': 0})

    def test_the_sentence_carries_the_read_time_in_cairo(self):
        rows, _ = self.run_rows([row('none', 'ليغا', '2026-12-10T20:00:00Z')])
        self.assertIn('10/12 01:08', rows[0]['reason_ar'])
        self.assertIn('القاهرة', rows[0]['reason_ar'])

    def test_a_read_page_after_kickoff_is_not_a_wait_but_still_says_when_it_was_read(self):
        rows, _ = self.run_rows([row('none', 'ليغا', '2026-12-09T20:00:00Z')])
        self.assertIs(rows[0]['waiting'], False)
        self.assertEqual(rows[0]['waiting_why'], 'kickoff_passed')
        self.assertEqual(rows[0]['reason_ar'], READ_SENTENCE)

    def test_the_competitions_other_fixtures_do_not_decide_this_row(self):
        """The old rule made this a wait: another fixture of the same competition carries an XI. This row was never
        read, so nobody can say what its page holds."""
        rows, _ = self.run_rows([row('both', 'ليغا', '2026-12-09T18:00:00Z'),
                                 row('none', 'ليغا', '2026-12-10T20:00:00Z', checked_at=None, read_mode=None)])
        self.assertIs(rows[1]['waiting'], False)
        self.assertEqual(rows[1]['waiting_why'], 'page_not_read')
        self.assertEqual(rows[1]['reason_ar'], b.NO_XI_AR)

    def test_a_cache_read_is_a_read(self):
        rows, _ = self.run_rows([row('none', 'ليغا', '2026-12-10T20:00:00Z', read_mode='cache')])
        self.assertIs(rows[0]['waiting'], True)

    def test_a_checked_at_without_a_read_mode_is_not_a_read(self):
        rows, _ = self.run_rows([row('none', 'ليغا', '2026-12-10T20:00:00Z', read_mode=None)])
        self.assertEqual(rows[0]['waiting_why'], 'page_not_read')

    def test_an_unreadable_kickoff_or_missing_competition_is_false_with_its_own_reason(self):
        rows, _ = self.run_rows([row('none', 'ليغا', None), row('none', None, '2026-12-10T20:00:00Z')])
        self.assertEqual(rows[0]['waiting_why'], 'kickoff_unreadable')
        self.assertEqual(rows[1]['waiting_why'], 'competition_unknown')
        self.assertFalse(rows[0]['waiting'] or rows[1]['waiting'])

    def test_a_registry_verdict_speaks_only_for_a_row_with_no_page_read(self):
        measured = {'ليغا': {'competition_ar': 'ليغا', 'read_at': '2026-12-09T17:34:00Z', 'listing_matches': 0,
                             'verdict': 'source_does_not_cover'}}
        rows, _ = self.run_rows([row('none', 'ليغا', '2026-12-10T20:00:00Z', checked_at=None, read_mode=None)], measured)
        self.assertEqual(rows[0]['reason_ar'], b.NOT_MAPPED_REASON_AR['source_does_not_cover'])
        rows, _ = self.run_rows([row('none', 'ليغا', '2026-12-10T20:00:00Z')], measured)
        self.assertEqual(rows[0]['reason_ar'], READ_SENTENCE)

    def test_an_unreadable_stamp_keeps_a_sentence_without_a_blank_time(self):
        rows, _ = self.run_rows([row('none', 'ليغا', '2026-12-10T20:00:00Z', checked_at='not-a-time')])
        self.assertEqual(rows[0]['reason_ar'], b.WAITING_AR)

    def test_other_states_are_untouched(self):
        rows, out = self.run_rows([row('both', 'ليغا', '2026-12-09T18:00:00Z'),
                                   row('not_mapped', 'ليغا', '2026-12-10T20:00:00Z', reason='x'),
                                   row('read_zero', 'ليغا', '2026-12-10T20:00:00Z', reason=b.READ_ZERO_AR)])
        for r in rows:
            self.assertNotIn('waiting', r)
        self.assertEqual(out, {'waiting': 0, 'not_waiting': 0})

    def test_every_row_that_was_read_carries_the_read_time(self):
        rows, _ = self.run_rows([row('none', 'ليغا', '2026-12-10T20:00:00Z'),
                                 row('none', 'آخر', '2026-12-09T09:00:00Z')])
        for r in rows:
            self.assertEqual(r['reason_ar'], READ_SENTENCE)


if __name__ == '__main__':
    unittest.main()
