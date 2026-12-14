#!/usr/bin/env python3
"""A row that says why it lost a field is not a silent loss, and the guard only asks that.

The deep dataset stopped publishing at 2026-12-10T11:22Z on
`REFUSED write: coverage lost without a written reason {"goals": {"present": [383, 381], "checked_absent":
[425, 418]}}`. Eight rows had moved: six from checked_absent to missing and two from present to missing, and
every one of them carried `absent.goals` - `goals_published_in_centre` six times and `goals_fewer_than_score`
twice. The guard counted only a move into `checked_absent` as accounting, so a row that said why in words the
classifier calls a defect froze the file, and the file that stayed published was the one reporting FEWER
defects than the build had found. That is backwards: `missing` is the defect counter, so the guard's question
is whether the row said anything at all, not which state word it landed in.

The teeth are kept: a row that loses a value and states no reason at all still refuses the write.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import build_match_details_feed as feed  # noqa: E402

# a removal points at a read taken in this cycle; without one it is a silent loss (parent 2026-12-14)
def _now():
    return feed.datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")


def READ():
    return {"source": "match_center.json", "read_at": _now(), "rows": 12}



def index(rows, present, checked_absent, missing=0):
    """A previous or new index carrying only what the guard reads."""
    return {
        "coverage_counts": {"goals": {"present": present, "checked_absent": checked_absent,
                                      "not_read_this_cycle": 0, "not_probed": 0, "missing": missing}},
        "matches": rows,
    }


def row(has_goals, reason=None, absent_other=None):
    r = {"has": {"goals": bool(has_goals)}}
    absent = dict(absent_other or {})
    if reason:
        absent["goals"] = reason
    if absent:
        r["absent"] = absent
    return r


class TheDropIsJudgedOnWhatTheRowSays(unittest.TestCase):

    def test_a_row_that_states_a_reason_is_not_a_loss(self):
        # the exact shape that froze the dataset: present 383 -> 381, checked_absent 425 -> 418
        prev = index({"a": row(True), "b": row(False), "c": row(False)}, 383, 425, missing=2)
        new = index({"a": row(False, "goals_fewer_than_score"),
                     "b": row(False, "goals_published_in_centre"),
                     "c": row(False, "goals_published_in_centre")}, 381, 417, missing=10)
        self.assertEqual(feed.coverage_lost(prev, new), {})

    def test_a_row_that_states_nothing_still_refuses(self):
        prev = index({"a": row(True)}, 383, 425)
        new = index({"a": row(False)}, 381, 417, missing=10)
        lost = feed.coverage_lost(prev, new)
        self.assertEqual(list(lost), ["goals"])
        self.assertEqual(lost["goals"]["present"], [383, 381])
        self.assertEqual(lost["goals"]["rows"], ["a"])
        self.assertEqual(lost["goals"]["rows_lost"], 1)

    def test_a_move_into_checked_absent_is_still_accounted(self):
        # the rule the guard had before this change, unchanged
        prev = index({"a": row(True), "b": row(False)}, 383, 425)
        new = index({"a": row(False, "probed_empty"), "b": row(False)}, 382, 426)
        self.assertEqual(feed.coverage_lost(prev, new), {})

    def test_a_row_the_build_removed_is_not_coverage_lost(self):
        # a ghost leaves the index by a written rule and its fields leave with it
        prev = index({"a": row(True), "ghost": row(True)}, 383, 425)
        new = index({"a": row(True)}, 382, 425)
        self.assertEqual(feed.coverage_lost(prev, new, ghosts_dropped={"ghost": {"reason": "another date", "read": READ()}}), {})

    def test_a_reason_on_another_field_does_not_account_for_this_one(self):
        prev = index({"a": row(True)}, 383, 425)
        new = index({"a": row(False, absent_other={"stats": "probed_empty"})}, 381, 417)
        self.assertEqual(list(feed.coverage_lost(prev, new)), ["goals"])

    def test_a_move_between_the_two_not_read_columns_is_not_a_loss(self):
        # 2026-12-12: `not_read_this_cycle` left `not_probed`. Neither column holds a value, so a row moving
        # between them cannot be a loss of coverage and the guard must not refuse the write for it.
        prev = index({"a": row(False, "not_probed")}, 0, 0)
        new = index({"a": row(False, "not_read_this_cycle")}, 0, 0)
        self.assertEqual(feed.coverage_lost(prev, new), {})

    def test_a_rise_in_present_is_never_a_loss(self):
        prev = index({"a": row(False)}, 381, 425)
        new = index({"a": row(True)}, 383, 425)
        self.assertEqual(feed.coverage_lost(prev, new), {})

    def test_the_eight_rows_that_froze_the_file_are_the_two_reasons_on_the_served_index(self):
        """The tokens the served index actually carried, so this test names the incident, not a fixture."""
        for token in ("goals_published_in_centre", "goals_fewer_than_score"):
            prev = index({"k": row(True)}, 383, 425)
            new = index({"k": row(False, token)}, 381, 417)
            with self.subTest(token=token):
                self.assertEqual(feed.coverage_lost(prev, new), {},
                                 "%s states why the block is gone, so it cannot be a silent loss" % token)


if __name__ == "__main__":
    unittest.main()
