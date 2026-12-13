"""The gate is the app's number, and a row with no read clock is not fresh.

Owner 2026-12-13 (parent): measured 17:10Z-18:08Z on the served lane - a Cloudflare challenge every five minutes,
the first attempt after every pause challenged again, four of ten in-play rows 450 s to 760 s old, and the document
still said `age_s: 4`. The app asks the file how fresh it is and the file answers about its own bytes.

The fields the app reads (`lane_blocked`, `live_rows`) are written by the worker that serves the document; the Python
side keeps the gate and the count, and tests/test_the_gate_is_one_number.py proves the two sides agree on the number.
"""
import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import lane_blocked as LB  # noqa: E402

NOW = dt.datetime(2026, 12, 13, 17, 40, tzinfo=dt.timezone.utc)


class TheInPlayRowsPastTheGate(unittest.TestCase):
    def rows(self):
        return {
            'a': {'status': 'LIVE', 'score_read_age_s': 30},
            'b': {'status': 'LIVE', 'score_read_age_s': 300},
            'c': {'status': 'LIVE', 'score_read_age_s': None},
            'd': {'status': 'FT', 'score_read_age_s': 400000},
            'e': {'status': 'HT', 'read_at_utc': '2026-12-13T17:20:00Z'},   # 20 min, no age field
        }

    def test_a_finished_row_is_not_in_play_however_old(self):
        got = LB.rows_past_the_gate(self.rows(), NOW)
        self.assertEqual(4, got['in_play'])
        self.assertNotIn('d', [r['key'] for r in got['rows']])

    def test_a_row_with_no_read_clock_is_past_the_gate(self):
        got = LB.rows_past_the_gate(self.rows(), NOW)
        keys = [r['key'] for r in got['rows']]
        self.assertIn('c', keys)
        self.assertIn('b', keys)
        self.assertIn('e', keys)
        self.assertNotIn('a', keys)

    def test_the_gate_is_the_apps_own_number(self):
        self.assertEqual(120, LB.GATE_S)

    def test_a_row_read_from_its_own_clock_not_the_files(self):
        # `e` carries no age field; its age comes from its own read instant, not from anything about the file
        got = LB.rows_past_the_gate({'e': {'status': 'HT', 'read_at_utc': '2026-12-13T17:20:00Z'}}, NOW)
        self.assertEqual(1200, got['rows'][0]['age_s'])


if __name__ == '__main__':
    unittest.main()
