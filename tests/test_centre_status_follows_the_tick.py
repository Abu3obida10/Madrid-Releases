"""A tick that says the match is being played outranks a row that says it has not started.

Measured on 2026-12-09 at 13:53Z: a fixture 37 minutes before its published kickoff carried a LIVE tick at minute
15 while the centre still said not_started, and by 14:53Z the same row was at minute 51 with the page on the second
half - so the published kickoff was wrong and the row said "coming up" about a match in progress. The published
kickoff is not moved by this: the minute arithmetic depends on where in the match the read landed, so it is
published beside the row as evidence and never used as a correction.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_match_center as C


def row(**kw):
    rec = {'match_key': 'k', 'kickoff_utc': '2026-12-09T13:00:00Z', 'status': 'not_started',
           'kickoff_source': 'https://example.test/page', 'kickoff_source_kind': 'own_read'}
    rec.update(kw)
    return rec


LIVE = {'status': 'LIVE', 'minute': 15, 'minute_at': '2026-12-09T13:15:00Z'}


class TheStatusFollowsTheTick(unittest.TestCase):
    def test_a_live_tick_lifts_a_not_started_row(self):
        rec = row()
        C.apply_live(rec, {}, LIVE)
        self.assertEqual(rec['status'], 'live')

    def test_a_scheduled_row_is_lifted_too(self):
        rec = row(status='scheduled')
        C.apply_live(rec, {}, LIVE)
        self.assertEqual(rec['status'], 'live')

    def test_a_finished_row_is_not_demoted_to_live(self):
        rec = row(status='finished', score_home=2, score_away=1)
        C.apply_live(rec, {}, LIVE)
        self.assertEqual(rec['status'], 'finished')

    def test_a_void_tick_does_not_become_live(self):
        rec = row()
        C.apply_live(rec, {}, {'status': 'LIVE', 'minute': 15, 'minute_at': '2026-12-09T13:15:00Z',
                               'status_text': 'cancelled'})
        self.assertNotEqual(rec['status'], 'live')


class TheKickoffIsMeasuredNotMoved(unittest.TestCase):
    def test_the_published_kickoff_and_its_source_are_untouched(self):
        rec = row()
        C.apply_live(rec, {}, LIVE)
        self.assertEqual(rec['kickoff_utc'], '2026-12-09T13:00:00Z')
        self.assertEqual(rec['kickoff_source'], 'https://example.test/page')
        self.assertEqual(rec['kickoff_source_kind'], 'own_read')

    def test_the_implied_start_and_the_difference_are_published(self):
        rec = row()
        C.apply_live(rec, {}, LIVE)
        # read at 13:15 with minute 15 and no break behind it: the match started at 13:00, which is what was published
        self.assertEqual(rec['kickoff_implied_utc'], '2026-12-09T13:00:00Z')
        self.assertEqual(rec['kickoff_disagreement_minutes'], 0.0)

    def test_a_second_half_minute_adds_the_break_back(self):
        rec = row(kickoff_utc='2026-12-09T14:30:00Z')
        C.apply_live(rec, {}, {'status': 'LIVE', 'minute': 55, 'minute_at': '2026-12-09T15:12:00Z'})
        # 15:12 minus (55 + 15) = 14:02, which is 28 minutes before the published 14:30
        self.assertEqual(rec['kickoff_implied_utc'], '2026-12-09T14:02:00Z')
        self.assertEqual(rec['kickoff_disagreement_minutes'], -28.0)

    def test_a_tick_with_no_minute_publishes_no_arithmetic(self):
        rec = row()
        C.apply_live(rec, {}, {'status': 'LIVE', 'minute': None, 'minute_at': '2026-12-09T13:15:00Z'})
        self.assertEqual(rec['status'], 'live')
        self.assertNotIn('kickoff_implied_utc', rec)
        self.assertNotIn('kickoff_disagreement_minutes', rec)


if __name__ == '__main__':
    unittest.main()
