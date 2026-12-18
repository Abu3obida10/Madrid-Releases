#!/usr/bin/env python3
"""`score_state` on the centre's rows, in the worker's own vocabulary: null when the score is readable.

Owner 2026-12-18 (parent 21:19 EET). The app reads `score_state` (build 701, `59e67095`) by name:

    CardState.kt:196            const val SCORE_UNREADABLE = "score_unreadable"
    CardState.kt:125            if (scoreState?.trim()?.lowercase() == SCORE_UNREADABLE && !hasScore(scoreHome, scoreAway))
    MatchDetailScreen.kt:1291   m.scoreState == CardState.SCORE_UNREADABLE -> Text("النتيجة مش مقروءة")

The centre published no such key at all (911 rows, `generated_utc 2026-12-18T19:03:57Z`), so that screen code was dead
on the home screen while the worker was already writing `score_state` on `live_ticks` (disputed 4, pin_unverified 1).

The rule is the worker's, word for word - two vocabularies for one fact in two files is how a contradiction is born:
null when the score is readable, `score_unreadable` when there is no score and the fixture is more than 130 minutes
past kickoff. A fixture that has not started has no score because it has not begun, and calling that unreadable would
be a lie on 441 rows.
"""
import datetime as dt
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_match_center as B  # noqa: E402

NOW = dt.datetime(2026, 12, 18, 21, 0, 0, tzinfo=dt.timezone.utc)


def _row(ko, home=None, away=None, status='not_started'):
    return {'match_key': 'k', 'kickoff_utc': ko, 'score_home': home, 'score_away': away, 'status': status}


class TheCentreSaysWhenAScoreIsUnreadable(unittest.TestCase):
    def test_a_row_with_a_score_is_readable_and_says_nothing(self):
        row = _row('2026-12-18T13:00:00Z', 2, 1, 'finished')
        B.annotate_score_state([row], NOW)
        self.assertIsNone(row['score_state'], 'a readable score must not carry a word')

    def test_a_row_two_hundred_minutes_past_kickoff_without_a_score_is_unreadable(self):
        row = _row('2026-12-18T17:00:00Z', None, None, 'finished')
        B.annotate_score_state([row], NOW)
        self.assertEqual(row['score_state'], 'score_unreadable')

    def test_an_old_fixture_with_no_score_is_still_marked(self):
        # 2026-12-18 (parent 21:22:50 EET): a null row is not a quiet row - the screen shows the kickoff time where
        # the result belongs, so the mark has no upper bound. Eight days old and still marked, because it is true.
        row = _row('2026-12-10T18:00:00Z', None, None, 'finished')
        B.annotate_score_state([row], NOW)
        self.assertEqual(row['score_state'], 'score_unreadable')

    def test_the_oldest_rows_are_marked_too(self):
        row = _row('2026-11-20T18:00:00Z', None, None, 'finished')
        B.annotate_score_state([row], NOW)
        self.assertEqual(row['score_state'], 'score_unreadable')

    def test_a_row_that_has_not_kicked_off_is_not_unreadable(self):
        row = _row('2026-12-20T16:00:00Z', None, None, 'not_started')
        B.annotate_score_state([row], NOW)
        self.assertIsNone(row['score_state'], '441 not_started rows would be called unreadable')

    def test_a_live_row_inside_the_window_is_not_unreadable_yet(self):
        row = _row('2026-12-18T20:40:00Z', None, None, 'live')
        B.annotate_score_state([row], NOW)
        self.assertIsNone(row['score_state'])

    def test_the_counts_are_the_two_numbers_the_owner_asked_for(self):
        rows = [_row('2026-12-18T13:00:00Z', 2, 1, 'finished'), _row('2026-12-18T17:00:00Z', None, None, 'finished'),
                _row('2026-12-20T16:00:00Z', None, None, 'not_started')]
        counts = B.annotate_score_state(rows, NOW)
        self.assertEqual(counts, {'readable': 2, 'score_unreadable': 1})

    def test_the_key_is_written_on_every_row(self):
        rows = [_row('2026-12-18T13:00:00Z', 2, 1, 'finished'), _row('2026-12-20T16:00:00Z', None, None, 'not_started')]
        B.annotate_score_state(rows, NOW)
        self.assertTrue(all('score_state' in r for r in rows), 'a missing key is not the same as a null one')


if __name__ == '__main__':
    unittest.main()
