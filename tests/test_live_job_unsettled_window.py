"""The read window follows the fixture's state, not only its scheduled kickoff, and one row can be asked for.

A fixture that starts ninety minutes late leaves the three-hour window while it is still being played, and its row
then freezes at whatever the last read said: on 2026-12-09 five Iraqi league rows still read `delayed` 172 minutes
after kickoff with the result published at the source. The window is the thing that ended the reads, so the window
is what has to know that an unsettled row is not over. `--match` is the other half: one suspicious row, re-read on
request, without a full pass and without the shrink guard refusing the result.
"""
import datetime as dt
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'scripts'))

import live_job as L  # noqa: E402

NOW = dt.datetime(2026, 12, 9, 13, 55, tzinfo=dt.timezone.utc)


def a_fixture(kickoff, key='2026-12-09|11:00|ys:1|ys:2', mid='165213'):
    return {'match_key': key, 'kickoff_utc': kickoff, 'ys_match_id': mid}


class TheWindowFollowsTheState(unittest.TestCase):
    def test_a_settled_row_inside_the_scheduled_window_is_a_candidate(self):
        m = a_fixture('2026-12-09T12:00:00Z')
        self.assertTrue(L.in_window(m, {'status': 'finished'}, NOW))

    def test_a_settled_row_past_the_scheduled_window_is_not(self):
        m = a_fixture('2026-12-09T09:00:00Z')
        self.assertFalse(L.in_window(m, {'status': 'finished'}, NOW))

    def test_a_delayed_row_past_the_scheduled_window_is_still_a_candidate(self):
        m = a_fixture('2026-12-09T11:00:00Z')
        self.assertTrue(L.in_window(m, {'status': 'delayed'}, NOW))

    def test_a_live_row_past_the_scheduled_window_is_still_a_candidate(self):
        m = a_fixture('2026-12-09T11:00:00Z')
        self.assertTrue(L.in_window(m, {'status': 'live'}, NOW))

    def test_a_row_whose_note_says_delayed_counts_as_unsettled(self):
        # match_live.json says `scheduled` with the source's word kept in status_note: the mirror's own shape
        m = a_fixture('2026-12-09T11:00:00Z')
        self.assertTrue(L.in_window(m, {'status': 'scheduled', 'status_note': 'delayed'}, NOW))

    def test_the_unsettled_window_has_an_outer_bound(self):
        # six hours after kickoff the row is out whatever it says: a window with no far edge is a read every hour
        # for the rest of the season
        m = a_fixture('2026-12-09T07:00:00Z')
        self.assertFalse(L.in_window(m, {'status': 'delayed'}, NOW))

    def test_a_fixture_with_no_kickoff_is_never_a_candidate(self):
        self.assertFalse(L.in_window({'match_key': 'x'}, {'status': 'delayed'}, NOW))


class OneRowCanBeAskedFor(unittest.TestCase):
    def test_only_bypasses_every_window(self):
        m = a_fixture('2026-12-09T07:00:00Z')
        self.assertTrue(L.in_window(m, {'status': 'finished'}, NOW, only='2026-12-09|11:00|ys:1|ys:2'))

    def test_only_accepts_the_ys_id_too(self):
        m = a_fixture('2026-12-09T07:00:00Z')
        self.assertTrue(L.in_window(m, {}, NOW, only='165213'))

    def test_only_refuses_a_different_row(self):
        m = a_fixture('2026-12-09T07:00:00Z')
        self.assertFalse(L.in_window(m, {'status': 'delayed'}, NOW, only='2026-12-09|20:00|ys:9|ys:8'))


class AnUnsettledRowRanksWithTheLiveRows(unittest.TestCase):
    def test_a_delayed_row_past_the_live_band_still_ranks_first(self):
        m = {'kickoff_utc': '2026-12-09T11:00:00Z'}
        row = {'status': 'delayed', 'read_at_utc': '2026-12-09T13:00:00Z'}
        self.assertEqual(L.priority(m, row, NOW)[0], 0)

    def test_a_finished_row_past_the_live_band_keeps_its_own_rank(self):
        m = {'kickoff_utc': '2026-12-09T11:00:00Z'}
        row = {'status': 'finished', 'read_at_utc': '2026-12-09T13:00:00Z', 'stadium_ar': 'x', 'referee_ar': 'y'}
        self.assertNotEqual(L.priority(m, row, NOW)[0], 0)


if __name__ == '__main__':
    unittest.main()
