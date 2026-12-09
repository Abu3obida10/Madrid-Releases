"""A delayed tick is not a read, so the row's read time does not move for it.

read_at_utc answers one question: when was this row's match page last read. The delayed branch of apply_lane writes
a status and a note and reads nothing, and it used to move read_at_utc anyway - so a row nobody had read for five
hours published a read time five seconds old. Absence is honest; a wrong instant is not.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'scripts'))

from live_from_lane import apply_lane  # noqa: E402

READ = '2026-12-09T11:20:00Z'
NOW = '2026-12-09T13:55:00Z'


def a_row(**kw):
    r = {'match_key': 'a', 'status': 'not_started', 'minute': None, 'score_home': None, 'score_away': None,
         'channel_ar': 'X', 'commentator_ar': 'Y', 'read_at_utc': READ}
    r.update(kw)
    return r


class ADelayedTickIsNotARead(unittest.TestCase):
    def test_a_delayed_tick_leaves_the_read_time_where_the_last_real_read_put_it(self):
        live = {'rows': [a_row()]}
        apply_lane(live, {'matches': {'a': {'status': 'DELAYED'}}}, NOW)
        row = live['rows'][0]
        self.assertEqual((row['status'], row['status_note']), ('scheduled', 'delayed'))
        self.assertEqual(row['read_at_utc'], READ)

    def test_a_row_never_read_stays_null_rather_than_taking_the_mirror_clock(self):
        live = {'rows': [a_row(read_at_utc=None)]}
        apply_lane(live, {'matches': {'a': {'status': 'DELAYED'}}}, NOW)
        self.assertIsNone(live['rows'][0]['read_at_utc'])

    def test_a_live_tick_still_moves_it(self):
        live = {'rows': [a_row()]}
        apply_lane(live, {'matches': {'a': {'status': 'LIVE', 'minute_text': "35'", 'home_goals': 1,
                                            'away_goals': 0, 'confidence': {'score': 'single'}}}}, NOW)
        self.assertEqual(live['rows'][0]['read_at_utc'], NOW)


if __name__ == '__main__':
    unittest.main()
