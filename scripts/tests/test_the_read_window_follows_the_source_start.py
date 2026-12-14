"""A late kickoff moves the window, because the window is about the match and not about the timetable.

Owner 2026-12-14 (parent): the candidate window counted from the SCHEDULED kickoff, so a fixture that started late
left the window before it finished. The read stopped, the row kept the last thing it said, and the source went on to
publish the final score. These cases pin the window to the source's own start.
"""
import os
import sys
import unittest
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import live_job as L  # noqa: E402


def _t(s):
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


FIXTURE = {"match_key": "2026-12-14|20:00|ys:1|ys:2", "ys_match_id": "1",
           "kickoff_utc": "2026-12-14T20:00:00Z"}
DELAYED = {"status": "delayed", "status_note": "delayed"}


class TheWindowFollowsTheMatch(unittest.TestCase):

    def test_a_delayed_row_is_still_a_candidate_after_the_old_180_minute_cut(self):
        # 23:30Z is 210 minutes past a 20:00 kickoff: the old rule stopped here, and the match was still playing
        self.assertTrue(L.in_window(FIXTURE, DELAYED, _t("2026-12-14T23:30:00Z")))

    def test_the_source_start_moves_the_window_not_the_scheduled_time(self):
        # the source says it started at 22:00; at 03:00 the match is 5 h old and inside the six-hour window, while
        # the scheduled time would have put it 7 h back and out of it
        prev = dict(DELAYED, source_start_utc="2026-12-14T22:00:00Z")
        self.assertTrue(L.in_window(FIXTURE, prev, _t("2026-12-15T03:00:00Z")))
        self.assertFalse(L.in_window(FIXTURE, DELAYED, _t("2026-12-15T03:00:00Z")))

    def test_the_source_start_is_the_anchor_and_the_schedule_is_the_fallback(self):
        prev = {"source_start_utc": "2026-12-14T22:00:00Z"}
        self.assertEqual(_t("2026-12-14T22:00:00Z"), L.source_anchor(FIXTURE, prev))
        self.assertEqual(_t("2026-12-14T20:00:00Z"), L.source_anchor(FIXTURE, {}))

    def test_a_finished_row_is_not_read_again(self):
        prev = {"status": "finished", "source_start_utc": "2026-12-14T22:00:00Z"}
        self.assertFalse(L.in_window(FIXTURE, prev, _t("2026-12-15T03:00:00Z")))

    def test_the_window_still_ends(self):
        prev = dict(DELAYED, source_start_utc="2026-12-14T22:00:00Z")
        self.assertFalse(L.in_window(FIXTURE, prev, _t("2026-12-15T05:00:00Z")))


if __name__ == "__main__":
    unittest.main()
