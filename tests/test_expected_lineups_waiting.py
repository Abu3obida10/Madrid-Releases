#!/usr/bin/env python3
"""`none` is a wait or it is not, and the row's own page read decides which - and what the row says.

the flag was decided by a fact about OUR FILE - does another fixture of the
same competition in the same file carry an XI - so a row whose own 365 page had been read and carried no starting XI
was published as `waiting: false` with «البطولة دي مااتفحصتش عند المصدر لسه». Measured on the published file of
2026-12-09T23:08Z: all 46 `none` rows carry a `game_365_id`, a per-row `checked_at` and `read_mode: live`, and
`xi_state: not_published` on both sides. The source was read, once per fixture.

2026-12-11: the screen draws ONE sentence for every row with no lineup - «التشكيلة لسه ما نزلتش» - because a reader
wants to know whether the sheet is there, not which source was asked or how many times. The read time, the read
count and the coverage verdict stay on the row as fields, which is what the tests below check: `waiting` and
`waiting_why` still say which branch decided, `checks_without_xi` still counts the reads, and none of it is drawn.
"""
import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

import build_expected_lineups as b  # noqa: E402

NOW = dt.datetime(2026, 12, 9, 23, 39, tzinfo=dt.timezone.utc)
READ_AT = '2026-12-09T23:08:25.658169+00:00'          # 01:08 Cairo on 2026-12-10
READ_SENTENCE = b.NO_LINEUP_AR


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

    def test_the_sentence_carries_no_read_time_and_the_row_carries_it(self):
        """The time is evidence for us, not copy for him: it stays in `checked_at` and leaves the sentence."""
        rows, _ = self.run_rows([row('none', 'ليغا', '2026-12-10T20:00:00Z')])
        self.assertEqual(rows[0]['reason_ar'], b.NO_LINEUP_AR)
        self.assertNotIn('01:08', rows[0]['reason_ar'])
        self.assertNotIn('القاهرة', rows[0]['reason_ar'])
        self.assertEqual(rows[0]['checked_at'], READ_AT)

    def test_a_read_page_after_kickoff_is_not_a_wait_but_still_says_when_it_was_read(self):
        rows, _ = self.run_rows([row('none', 'ليغا', '2026-12-09T20:00:00Z')])
        self.assertIs(rows[0]['waiting'], False)
        self.assertEqual(rows[0]['waiting_why'], 'kickoff_passed')
        self.assertEqual(rows[0]['reason_ar'], READ_SENTENCE)

    def test_the_competitions_other_fixtures_do_not_decide_this_row(self):
        """The old rule made this a wait: another fixture of the same competition carries an XI. This row was never
        read, so nobody can say what its page holds, and the row says we could not reach one."""
        rows, _ = self.run_rows([row('both', 'ليغا', '2026-12-09T18:00:00Z'),
                                 row('none', 'ليغا', '2026-12-10T20:00:00Z', checked_at=None, read_mode=None)])
        self.assertIs(rows[1]['waiting'], False)
        self.assertEqual(rows[1]['waiting_why'], 'page_not_read')
        self.assertEqual(rows[1]['reason_ar'], b.NO_PAGE_AR)

    def test_a_row_with_no_read_time_still_draws_the_one_sentence(self):
        rows, _ = self.run_rows([row('none', 'ليغا', '2026-12-10T20:00:00Z', checked_at='not-a-stamp')])
        self.assertEqual(rows[0]['reason_ar'], b.NO_LINEUP_AR)
        self.assertNotIn(':', rows[0]['reason_ar'])
        self.assertNotIn('القاهرة', rows[0]['reason_ar'])

    def test_the_read_count_stays_a_field_and_never_reaches_the_sentence(self):
        """The count is the fact the old sentence got wrong - one check printed where there had been 54. It is now
        the row's own field, so the lane can see it and the screen cannot draw it."""
        r = row('none', 'ليغا', '2026-12-10T20:00:00Z')
        r['checks_without_xi'] = 54
        rows, _ = self.run_rows([r])
        self.assertEqual(rows[0]['checks_without_xi'], 54)
        self.assertEqual(rows[0]['reason_ar'], b.NO_LINEUP_AR)
        self.assertNotIn('54', rows[0]['reason_ar'])

    def test_a_read_row_in_a_competition_the_listing_does_not_carry_is_not_a_wait(self):
        """2026-12-11: the row's own page was read and its competition is not in the source's day listing, so no
        build can reach a page for it. `waiting` there promises a read nobody will make; the row says what was
        measured instead, and carries the measurement it was drawn from."""
        not_listed = {'الدوري العراقي': {'competition_ar': 'الدوري العراقي', 'read_at': '2026-12-09T17:34:00Z',
                                         'listing_matches': 0,
                                         'verdict': 'listing_does_not_carry_this_competition'}}
        rows, out = self.run_rows([row('none', 'الدوري العراقي', '2026-12-10T18:00:00Z')], not_listed)
        self.assertIs(rows[0]['waiting'], False)
        self.assertEqual(rows[0]['waiting_why'], 'source_does_not_cover')
        self.assertEqual(rows[0]['coverage'], 'source_does_not_cover')
        self.assertEqual(rows[0]['coverage_evidence']['read_at'], '2026-12-09T17:34:00Z')
        self.assertEqual(rows[0]['reason_ar'], b.NO_LINEUP_AR)
        self.assertEqual(out, {'waiting': 0, 'not_waiting': 1})

    def test_the_counter_adds_this_builds_read_to_the_count_already_on_the_row(self):
        base = {}
        self.assertEqual(b.count_read_without_xi(base, {'checks_without_xi': 53}, 'none'), 54)
        self.assertEqual(base['checks_without_xi'], 54)
        self.assertEqual(b.count_read_without_xi({}, None, 'none'), 1)
        self.assertEqual(b.count_read_without_xi({}, {'checks_without_xi': 'x'}, 'none'), 1)
        self.assertEqual(b.count_read_without_xi({}, {'checks_without_xi': 3}, 'both'), 0)

    def test_the_count_says_which_read_it_started_at(self):
        """A row first seen hours before this field existed reads 1, and the number alone would say "looked at once,
        ever". `checks_without_xi_since` is the read that opened the count, so the row dates its own counting."""
        first = {'checked_at': '2026-12-10T22:48:00Z'}
        self.assertEqual(b.count_read_without_xi(first, None, 'none'), 1)
        self.assertEqual(first['checks_without_xi_since'], '2026-12-10T22:48:00Z')
        second = {'checked_at': '2026-12-10T23:05:00Z'}
        self.assertEqual(b.count_read_without_xi(
            second, {'checks_without_xi': 1, 'checks_without_xi_since': '2026-12-10T22:48:00Z'}, 'none'), 2)
        self.assertEqual(second['checks_without_xi_since'], '2026-12-10T22:48:00Z')

    def test_a_count_inherited_without_a_start_dates_nothing_instead_of_borrowing_a_read(self):
        """A file written before the field existed carries a count with no start. The row says so - no `since` -
        rather than stamping this read and claiming the count began here."""
        base = {'checked_at': '2026-12-10T23:05:00Z'}
        self.assertEqual(b.count_read_without_xi(base, {'checks_without_xi': 54}, 'none'), 55)
        self.assertIsNone(base['checks_without_xi_since'])

    def test_a_row_with_no_kickoff_says_why_it_is_not_a_wait(self):
        rows, _ = self.run_rows([row('none', 'ليغا', None)])
        self.assertIs(rows[0]['waiting'], False)
        self.assertEqual(rows[0]['waiting_why'], 'kickoff_unreadable')

    def test_the_registry_separates_the_two_reasons_a_row_has_no_page_and_never_writes_a_sentence(self):
        not_listed = {'الدوري العراقي': {'competition_ar': 'الدوري العراقي',
                                         'read_at': '2026-12-09T17:34:00Z', 'listing_matches': 0,
                                         'verdict': 'listing_does_not_carry_this_competition'}}
        rows, _ = self.run_rows([row('none', 'الدوري العراقي', '2026-12-10T18:00:00Z',
                                     checked_at=None, read_mode=None)], not_listed)
        self.assertEqual(rows[0]['waiting_why'], 'competition_not_in_listing')
        self.assertEqual(rows[0]['reason_ar'], b.NO_PAGE_AR)
        rows, _ = self.run_rows([row('none', 'ليغا', '2026-12-10T18:00:00Z',
                                     checked_at=None, read_mode=None)], not_listed)
        self.assertEqual(rows[0]['waiting_why'], 'page_not_read')

    def test_only_none_rows_are_touched(self):
        rows, out = self.run_rows([row('both', 'ليغا', '2026-12-10T18:00:00Z', reason=None),
                                   row('not_mapped', 'ليغا', '2026-12-10T18:00:00Z', reason=b.NO_PAGE_AR)])
        self.assertNotIn('waiting', rows[0])
        self.assertNotIn('waiting', rows[1])
        self.assertEqual(out, {'waiting': 0, 'not_waiting': 0})


if __name__ == '__main__':
    unittest.main()
