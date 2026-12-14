"""Every tick row states its own read age and which of the three states it is in.

Owner 2026-12-13 (parent): the freshness gate measured the file's age, so 216 ticks shared one age and all of them
passed a 120-second gate while the data behind them stood still. The worker publishes `source_read_utc` now, and
each row carries the instant its own score was read. What a row could not say is which of three facts a `null` age
is: the key was never written (the guard is not wired), the key is there and there is no read, or a read was
attempted and failed. None of the three is fresh, and the gate has to tell them apart.
"""
import datetime as dt
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import live_job as L  # noqa: E402

NOW = dt.datetime(2026, 12, 13, 17, 40, tzinfo=dt.timezone.utc)


class ARowStatesItsOwnReadAge(unittest.TestCase):
    def write(self, rows):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        old = L.TICKS
        L.TICKS = os.path.join(tmp, 'live_ticks.json')
        try:
            L.write_ticks(rows, NOW)
            with open(L.TICKS, encoding='utf-8') as fh:
                return json.load(fh)
        finally:
            L.TICKS = old

    def rows(self):
        return [
            {'match_key': '2026-12-13|17:00|ys:1|ys:2', 'kickoff_utc': '2026-12-13T17:00:00Z', 'status': 'live',
             'score_home': 1, 'score_away': 0, 'read_at_utc': '2026-12-13T17:39:30Z'},
            {'match_key': '2026-12-13|15:00|ys:3|ys:4', 'kickoff_utc': '2026-12-13T15:00:00Z', 'status': 'finished',
             'score_home': 2, 'score_away': 2, 'read_at_utc': None},
        ]

    def test_a_row_read_ten_minutes_ago_reports_its_own_age_not_the_files(self):
        doc = self.write(self.rows())
        row = doc['matches']['2026-12-13|17:00|ys:1|ys:2']
        self.assertEqual(30, row['score_read_age_s'])
        self.assertEqual('read', row['score_read_state'])
        self.assertLess(doc['age_s'], 5)   # the file is new; the row is 30 seconds old and says so

    def test_a_row_nobody_read_says_never_read_and_is_not_zero(self):
        doc = self.write(self.rows())
        row = doc['matches']['2026-12-13|15:00|ys:3|ys:4']
        self.assertIsNone(row['score_read_age_s'])
        self.assertEqual('never_read', row['score_read_state'])

    def test_a_failed_read_is_its_own_state(self):
        rows = self.rows()
        rows[1]['score_read_failed_at'] = '2026-12-13T17:20:00Z'
        doc = self.write(rows)
        self.assertEqual('read_failed', doc['matches']['2026-12-13|15:00|ys:3|ys:4']['score_read_state'])

    def test_every_row_carries_the_key_so_missing_is_not_one_of_the_states(self):
        doc = self.write(self.rows())
        for k, row in doc['matches'].items():
            self.assertIn('score_read_age_s', row, k)
            self.assertIn('score_read_state', row, k)


if __name__ == '__main__':
    unittest.main()
