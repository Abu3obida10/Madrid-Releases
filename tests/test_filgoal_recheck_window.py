"""The re-check window: a fixture inside the week before kickoff is read again, not judged on an old verdict.

Owner 2026-12-09 (parent 13:55). Measured on the 151 rows the details index calls unread: 62 have no slug naming
either team, 85 have a page for a different fixture of one of the clubs, 2 verify under the current rule already
(رين x موناكو, ليون x مارسيليا) and stay `no_candidate_page_verified` only because an entry is never re-tested,
and 2 need the aux-block fix. This file covers the second group: the rule that decides when a row is read again.
"""
import datetime
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import fetch_filgoal_pages as F  # noqa: E402

NOW = datetime.datetime(2026, 12, 9, 12, 0, 0)


def row(hours_out):
    ko = NOW + datetime.timedelta(hours=hours_out)
    return {'match_key': 'k', 'kickoff_utc': ko.strftime('%Y-%m-%dT%H:%M:%SZ')}


def page(hours_old, error=False):
    if error:
        return {'error': 'no_candidate_page_verified', 'tried': ['1']}
    return {'read_at_utc': (NOW - datetime.timedelta(hours=hours_old)).strftime('%Y-%m-%dT%H:%M:%SZ'),
            'filgoal_match_id': '1'}


class AWeekOutIsReadAgain(unittest.TestCase):
    def test_an_error_three_days_out_is_read_again_however_old_it_is(self):
        self.assertTrue(F.recheck_due(row(72), page(0, error=True), NOW))

    def test_an_error_retried_an_hour_ago_waits_its_six_hours(self):
        # 133 error rows sit inside the week: asking again on every half-hourly run is 6k page reads a day
        e = page(0, error=True)
        e['last_attempt_at'] = (NOW - datetime.timedelta(hours=1)).strftime('%Y-%m-%dT%H:%M:%SZ')
        self.assertFalse(F.recheck_due(row(72), e, NOW))
        e['last_attempt_at'] = (NOW - datetime.timedelta(hours=7)).strftime('%Y-%m-%dT%H:%M:%SZ')
        self.assertTrue(F.recheck_due(row(72), e, NOW))

    def test_the_two_rows_that_verify_today_are_inside_the_window(self):
        # 13 December, four days out at the time of the measurement
        self.assertTrue(F.recheck_due(row(96), page(200, error=True), NOW))

    def test_a_good_page_older_than_the_max_age_is_read_again(self):
        self.assertTrue(F.recheck_due(row(72), page(7), NOW))

    def test_a_good_page_read_an_hour_ago_is_left_alone(self):
        self.assertFalse(F.recheck_due(row(72), page(1), NOW))


class OutsideTheWindowNothingMoves(unittest.TestCase):
    def test_a_fixture_nine_days_out_is_not_re_read(self):
        self.assertFalse(F.recheck_due(row(216), page(200, error=True), NOW))

    def test_a_kickoff_in_the_past_is_not_re_read(self):
        self.assertFalse(F.recheck_due(row(-1), page(200, error=True), NOW))

    def test_a_row_with_no_kickoff_is_not_re_read(self):
        self.assertFalse(F.recheck_due({'match_key': 'k'}, page(200, error=True), NOW))

    def test_a_fixture_with_no_entry_is_a_job_already_not_a_recheck(self):
        self.assertFalse(F.recheck_due(row(72), None, NOW))

    def test_the_boundary_is_the_week_itself(self):
        self.assertTrue(F.recheck_due(row(167), page(200, error=True), NOW))
        self.assertFalse(F.recheck_due(row(169), page(200, error=True), NOW))


class EveryEntrySaysWhenItWasLastTried(unittest.TestCase):
    def test_an_attempt_writes_its_own_stamp_and_the_time_it_is_due_again(self):
        st = F.attempt_stamps(NOW)
        self.assertEqual(st['last_attempt_at'], '2026-12-09T12:00:00Z')
        self.assertEqual(st['recheck_after'], '2026-12-09T18:00:00Z')

    def test_the_stamp_is_what_the_rule_reads(self):
        # a row stamped now is not due, whatever else the entry carries
        e = dict(page(0, error=True), **F.attempt_stamps(NOW))
        self.assertFalse(F.recheck_due(row(72), e, NOW))
        self.assertTrue(F.recheck_due(row(72), e, NOW + datetime.timedelta(hours=7)))

    def test_an_entry_from_before_the_stamps_is_due_once(self):
        self.assertTrue(F.recheck_due(row(72), {'error': 'no_candidate_page_verified'}, NOW))


class TheDayPagesInsideTheWindowAreFetchedFresh(unittest.TestCase):
    def test_today_and_the_next_seven_days_are_in(self):
        for d in ('2026-12-09', '2026-12-12', '2026-12-16'):
            self.assertTrue(F.day_in_window(d, NOW), d)

    def test_a_day_outside_the_window_is_not(self):
        for d in ('2026-12-08', '2026-12-17', '2027-01-06'):
            self.assertFalse(F.day_in_window(d, NOW), d)

    def test_a_day_that_is_not_a_date_is_not_in(self):
        self.assertFalse(F.day_in_window('', NOW))
        self.assertFalse(F.day_in_window('not-a-date', NOW))


if __name__ == '__main__':
    unittest.main()
