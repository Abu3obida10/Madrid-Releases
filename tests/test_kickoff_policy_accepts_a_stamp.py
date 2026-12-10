#!/usr/bin/env python3
"""The moment may arrive as a datetime or as the ISO stamp its callers already hold.

`build_match_center.now_utc()` returns a formatted string, and `kickoff_policy.apply` took whatever it was given as
the moment. The pin branch is the only reader of that value, and it calls `.strftime` - so a string crashed the whole
centre build, and only on a build where a correction actually moved a kickoff. The suite stayed green because nothing
runs the builder; these tests hold the door that was open.
"""
import datetime as dt
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'scripts'))

import kickoff_policy as K  # noqa: E402

STAMP = '2026-12-10T04:00:00Z'
MOMENT = dt.datetime(2026, 12, 10, 4, 0, tzinfo=dt.timezone.utc)


def row():
    return {'match_key': '2026-12-20|13:30|ys:1|ys:2', 'date': '2026-12-20',
            'competition_ar': 'كأس', 'kickoff_utc': '2026-12-20T13:30:00Z',
            'status': 'not_started', 'home_team_id': 1, 'away_team_id': 2}


def pins(ko):
    return {'corrections': [{'home_team_id': 1, 'away_team_id': 2, 'date': '2026-12-20',
                             'kickoff_utc': ko, 'note_ar': 'الصح 13:00',
                             'evidence': {'source_url': 'https://example.com/m',
                                          'read_at_utc': '2026-12-10T02:15:00Z',
                                          'quote': 'kick off 13:00'}}]}


class TheMomentMayBeAStamp(unittest.TestCase):
    def test_a_stamp_where_a_moment_is_expected_does_not_raise(self):
        rows = [row()]
        K.apply(rows, slots={}, pins=pins('2026-12-20T13:00:00Z'), now=STAMP)
        rec = rows[0]
        self.assertEqual(rec['kickoff_utc'], '2026-12-20T13:00:00Z')
        self.assertEqual(rec['kickoff_previous_utc'], '2026-12-20T13:30:00Z')
        self.assertEqual(rec['kickoff_changed_at'], STAMP)

    def test_a_stamp_and_a_moment_write_the_same_row(self):
        from_stamp, from_moment = [row()], [row()]
        K.apply(from_stamp, slots={}, pins=pins('2026-12-20T13:00:00Z'), now=STAMP)
        K.apply(from_moment, slots={}, pins=pins('2026-12-20T13:00:00Z'), now=MOMENT)
        self.assertEqual(from_stamp[0], from_moment[0])

    def test_no_moment_at_all_still_works(self):
        rows = [row()]
        K.apply(rows, slots={}, pins=pins('2026-12-20T13:00:00Z'), now=None)
        self.assertEqual(rows[0]['kickoff_utc'], '2026-12-20T13:00:00Z')
        self.assertIn('kickoff_changed_at', rows[0])
