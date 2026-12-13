"""A row stops saying `delayed` 180 minutes after the kick-off was due, and says why.

Owner 2026-12-13 (parent): the worker marks a delayed row unknown after 180 minutes, but this mirror kept writing
`scheduled`/`delayed` for ever, so the worker received a lie and cleaned it up instead of receiving the truth. A
fixture is not "about to start" three hours late.
"""
import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import live_from_lane as l  # noqa: E402
import live_job as j  # noqa: E402


def row(kickoff):
    return {'match_key': 'k', 'kickoff_utc': kickoff, 'status': 'scheduled', 'status_note': 'delayed'}


class DelayedStopsBeingDelayed(unittest.TestCase):
    def test_inside_the_window_the_source_word_is_kept(self):
        r = row('2026-12-13T12:00:00Z')
        self.assertEqual(l.lane_status('DELAYED', r, '2026-12-13T14:00:00Z'), ('scheduled', 'delayed'))

    def test_past_180_minutes_the_row_says_unknown(self):
        r = row('2026-12-13T12:00:00Z')
        self.assertEqual(l.lane_status('DELAYED', r, '2026-12-13T15:01:00Z'), ('unknown', 'delayed_window_passed'))

    def test_the_boundary_is_180_minutes(self):
        r = row('2026-12-13T12:00:00Z')
        self.assertEqual(l.lane_status('DELAYED', r, '2026-12-13T14:59:00Z')[0], 'scheduled')
        self.assertEqual(l.lane_status('DELAYED', r, '2026-12-13T15:00:00Z')[0], 'unknown')

    def test_a_row_with_no_kickoff_cannot_be_judged_and_keeps_the_word(self):
        self.assertEqual(l.lane_status('DELAYED', {'match_key': 'k'}, '2026-12-13T15:01:00Z'),
                         ('scheduled', 'delayed'))

    def test_the_reason_is_written_on_the_row(self):
        r = row('2026-12-13T12:00:00Z')
        lane = {'matches': {'k': {'status': 'DELAYED'}}}
        l.apply_lane({'rows': [r]}, lane, '2026-12-13T15:30:00Z')
        self.assertEqual(r['status'], 'unknown')
        self.assertEqual(r['status_note'], 'delayed_window_passed')
        self.assertIn('three hours late', r['status_reason'])

    def test_a_delayed_row_is_not_read_forever(self):
        r = row('2026-12-13T12:00:00Z')
        now = dt.datetime(2026, 12, 13, 16, 0, tzinfo=dt.timezone.utc)
        self.assertFalse(j.in_window({'match_key': 'k', 'kickoff_utc': '2026-12-13T12:00:00Z'}, r, now))

    def test_a_delayed_row_inside_the_window_is_still_read(self):
        r = row('2026-12-13T12:00:00Z')
        now = dt.datetime(2026, 12, 13, 13, 0, tzinfo=dt.timezone.utc)
        self.assertTrue(j.in_window({'match_key': 'k', 'kickoff_utc': '2026-12-13T12:00:00Z'}, r, now))

    def test_a_finished_row_does_not_keep_the_delayed_note(self):
        # the served file carried a finished row with `status_note: delayed` - two opposite statements at once
        r = row('2026-12-13T12:00:00Z')
        lane = {'matches': {'k': {'status': 'FT'}}}
        l.apply_lane({'rows': [r]}, lane, '2026-12-13T15:30:00Z')
        self.assertEqual(r['status'], 'finished')
        self.assertNotIn('status_note', r)
        self.assertNotIn('status_reason', r)

    def test_a_postponed_row_does_not_keep_the_delayed_note(self):
        r = row('2026-12-13T12:00:00Z')
        lane = {'matches': {'k': {'status': 'POSTPONED'}}}
        l.apply_lane({'rows': [r]}, lane, '2026-12-13T15:30:00Z')
        self.assertEqual(r['status'], 'postponed')
        self.assertNotIn('status_note', r)


if __name__ == '__main__':
    unittest.main()
