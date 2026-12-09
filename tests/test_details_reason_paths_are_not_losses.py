#!/usr/bin/env python3
"""A reason that goes with the absence it described is not a published value that went missing.

`absent_reason.goals` is derived from the score in the same write, so it is written on the cycle a gap opens and
dropped on the cycle the gap closes. The stop rule reads every path the previous document carried, so it saw that
sentence disappear, called it a lost value, and froze the row on its last published version: 44 rows stopped on
the 16:45 build, every one of them for a sentence the same build had just rewritten. Two things keep it from
coming back: the pass that writes the reason runs before the guard, and reason paths are never a loss.
"""
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import build_match_details_feed as feed  # noqa: E402


def cycle(score_home, score_away, goals=None):
    """One row as the build hands it to the stop rule."""
    doc = {"score": {"home": score_home, "away": score_away}}
    if goals is not None:
        doc["goals"] = goals
    return doc


class TheReasonIsNotALostValue(unittest.TestCase):
    def test_a_reason_path_is_never_a_loss(self):
        self.assertFalse(feed.is_loss("absent_reason.goals"))
        self.assertFalse(feed.is_loss("absent_reason.venue"))

    def test_a_value_path_is_still_a_loss(self):
        # the exemption is for reasons only; a real value that goes still stops the row
        self.assertTrue(feed.is_loss("venue.name_ar"))
        self.assertTrue(feed.is_loss("referee.name_ar"))

    def test_two_cycles_of_the_same_reason_do_not_stop_the_row(self):
        first = cycle(1, 0)
        feed.apply_goals_absence(first)
        self.assertEqual(first["absent_reason"]["goals"],
                         feed.GOALS_ABSENT_SENTENCES["scored_match_without_goal_list"] % (1, 0))

        second = cycle(1, 0)
        feed.apply_goals_absence(second)
        self.assertEqual(feed.note_nested(second, first), [])
        self.assertNotIn("stopped", second)

    def test_the_reason_going_away_when_the_list_arrives_does_not_stop_the_row(self):
        first = cycle(1, 0)
        feed.apply_goals_absence(first)
        second = cycle(1, 0, goals=[{"minute": 12, "side": "home", "player": "x"}])
        feed.apply_goals_absence(second)
        self.assertEqual(feed.note_nested(second, first), [])
        self.assertNotIn("stopped", second)
        self.assertNotIn("goals", second.get("absent_reason") or {})

    def test_the_guard_running_first_does_not_lose_the_reason(self):
        # the old order, kept as a case: even if a caller checks before the pass writes, nothing stops
        first = cycle(2, 1)
        feed.apply_goals_absence(first)
        second = cycle(2, 1)
        self.assertEqual(feed.note_nested(second, first), [])
        self.assertNotIn("stopped", second)
        feed.apply_goals_absence(second)
        self.assertIn("goals", second["absent_reason"])

    def test_a_value_that_really_goes_still_stops_the_row(self):
        prev = {"venue": {"name_ar": "استاد", "city": {"name_ar": "القاهرة"}}, "score": {"home": 1, "away": 0}}
        doc = {"score": {"home": 1, "away": 0}}
        feed.note_nested(doc, prev, reads=["filgoal page"])
        self.assertIn("venue.name_ar", doc["stopped"]["fields"])


class ThePassRunsBeforeTheGuard(unittest.TestCase):
    """The order in the source is the fix; a test on the behaviour alone lets a reorder put it back."""

    def test_apply_goals_absence_is_called_before_the_stop_rule(self):
        path = os.path.join(ROOT, "scripts", "build_match_details_feed.py")
        with open(path, encoding="utf-8") as fh:
            src = fh.read()
        # the built row: the only place both calls appear on the same row
        block = src[src.index("stopped, allowed = note_dropped(doc, prev_row"):]
        before = src[:src.index("stopped, allowed = note_dropped(doc, prev_row")]
        self.assertIn("apply_goals_absence(doc)", before[-4000:],
                      "apply_goals_absence(doc) must run before note_dropped on the built row")
        # and it is not written a second time after the guard, where the reason would arrive too late again
        self.assertEqual(len(re.findall(r"^        apply_goals_absence\(doc\)$", src, re.M)), 1)


if __name__ == "__main__":
    unittest.main()
