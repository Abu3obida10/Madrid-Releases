#!/usr/bin/env python3
"""What the build does with a fixture: read it, carry the published row, or skip it.

`window_action` is the whole window decision in one place because the defect
it fixes was invisible inside `main()`. Measured against the published file of 2026-12-09T23:08Z: 22 fixtures kicked
off in the previous 24 hours and 21 of them had no row at all - the loop dropped every fixture the moment it was two
hours past kickoff, so a sheet that was published before kickoff survived only if the next build ran inside those two
hours. `carry` keeps the row that was written, with its own `checked_at`, and never re-reads the page.
"""
import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

import build_expected_lineups as b  # noqa: E402

NOW = dt.datetime(2026, 12, 9, 23, 39, tzinfo=dt.timezone.utc)


def at(hours):
    return NOW + dt.timedelta(hours=hours)


class Window(unittest.TestCase):
    def action(self, t, past=2, keep=24, days=3):
        return b.window_action(t, NOW, past, keep, days)

    def test_a_fixture_ahead_of_now_is_read(self):
        self.assertEqual(self.action(at(12)), 'read')

    def test_a_fixture_inside_the_read_window_is_read(self):
        self.assertEqual(self.action(at(-1.5)), 'read')

    def test_a_fixture_just_past_the_read_window_is_carried_not_dropped(self):
        self.assertEqual(self.action(at(-3)), 'carry')

    def test_a_fixture_inside_the_keep_window_is_carried(self):
        self.assertEqual(self.action(at(-23)), 'carry')

    def test_a_fixture_past_the_keep_window_is_skipped(self):
        self.assertEqual(self.action(at(-25)), 'skip')

    def test_a_fixture_past_the_days_ahead_is_skipped(self):
        self.assertEqual(self.action(at(24 * 3 + 1)), 'skip')

    def test_an_unreadable_kickoff_is_skipped(self):
        self.assertEqual(self.action(None), 'skip')

    def test_the_third_day_is_inside_the_window_the_workflow_asks_for(self):
        """`--days 3` is the flag the lane passes; 35 of the 88 fixtures in the next 72 hours were on day three."""
        self.assertEqual(self.action(at(36)), 'read')


class Competitions(unittest.TestCase):
    def counts(self, fixtures, unmapped=()):
        return b.competition_counts(fixtures, list(unmapped))

    def test_a_competition_with_an_xi_says_so(self):
        got = self.counts([{'competition_ar': 'ليغا', 'game_365_id': 1, 'state': 'both',
                            'home': {'starters': [1]}, 'checked_at': '2026-12-09T23:00:00Z'}])
        self.assertEqual(got['ليغا']['verdict'], 'source_covers_with_xi')
        self.assertEqual(got['ليغا']['mapped'], 1)
        self.assertEqual(got['ليغا']['with_xi'], 1)

    def test_a_competition_whose_page_was_read_with_no_xi_says_exactly_that(self):
        got = self.counts([{'competition_ar': 'الدوري العراقي', 'game_365_id': 2, 'state': 'none',
                            'checked_at': '2026-12-09T23:08:30Z'}])
        self.assertEqual(got['الدوري العراقي']['verdict'], 'source_covers_no_xi_yet')
        self.assertEqual(got['الدوري العراقي']['none_read'], 1)
        self.assertEqual(got['الدوري العراقي']['last_read_at'], '2026-12-09T23:08:30Z')

    def test_a_competition_with_no_page_at_all_is_not_mapped(self):
        got = self.counts([], [{'competition_ar': 'الدوري السوري'}])
        self.assertEqual(got['الدوري السوري']['verdict'], 'not_mapped')
        self.assertEqual(got['الدوري السوري']['unmapped'], 1)

    def test_the_counts_and_the_verdict_travel_together(self):
        got = self.counts([{'competition_ar': 'ليغا', 'game_365_id': 1, 'state': 'both',
                            'away': {'starters': [1]}, 'checked_at': '2026-12-09T22:00:00Z'},
                           {'competition_ar': 'ليغا', 'game_365_id': 2, 'state': 'none',
                            'checked_at': '2026-12-09T23:00:00Z'}])
        self.assertEqual(got['ليغا']['fixtures'], 2)
        self.assertEqual(got['ليغا']['mapped'], 2)
        self.assertEqual(got['ليغا']['with_xi'], 1)
        self.assertEqual(got['ليغا']['last_read_at'], '2026-12-09T23:00:00Z')


if __name__ == '__main__':
    unittest.main()
