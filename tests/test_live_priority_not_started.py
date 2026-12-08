"""A fixture that kicked off and still says not_started ranks with the live rows.

Owner 2026-12-08 (parent): 34 of today's 36 fixtures were read once before kickoff and then dropped to priority 1,
so they were never re-read while they were being played. The read time does not matter here; the state does.
"""
import datetime as dt
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'scripts'))

import live_job as L  # noqa: E402

NOW = dt.datetime(2026, 12, 8, 14, 0, tzinfo=dt.timezone.utc)


class AStartedFixtureThatIsStillNotStartedRanksLive(unittest.TestCase):
    def test_a_preseeded_row_read_before_kickoff_ranks_with_the_live_rows(self):
        m = {'kickoff_utc': '2026-12-08T12:15:00Z'}
        row = {'status': 'not_started', 'read_at_utc': '2026-12-08T11:40:00Z'}
        self.assertEqual(L.priority(m, row, NOW)[0], 0)

    def test_a_row_read_after_kickoff_and_still_not_started_also_ranks_live(self):
        m = {'kickoff_utc': '2026-12-08T13:00:00Z'}
        row = {'status': 'not_started', 'read_at_utc': '2026-12-08T13:05:00Z'}
        self.assertEqual(L.priority(m, row, NOW)[0], 0)

    def test_a_fixture_that_has_not_kicked_off_keeps_its_own_rank(self):
        m = {'kickoff_utc': '2026-12-08T20:00:00Z'}
        row = {'status': 'not_started', 'read_at_utc': None}
        self.assertEqual(L.priority(m, row, NOW)[0], 1)

    def test_a_finished_row_keeps_its_own_rank(self):
        # 09:00Z + 165 minutes is 11:45Z, so at 14:00Z this row is past the live window: finished rows are not
        # pulled back into it by this change.
        m = {'kickoff_utc': '2026-12-08T09:00:00Z'}
        row = {'status': 'finished', 'read_at_utc': '2026-12-08T11:40:00Z'}
        self.assertEqual(L.priority(m, row, NOW)[0], 1)


if __name__ == '__main__':
    unittest.main()
