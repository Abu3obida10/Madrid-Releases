#!/usr/bin/env python3
"""A conflict the stats lane recorded and the document does not carry has to go red.

The gate counted the conflicts the stats lane recorded (10 on 2026-12-11) and nothing counted the ones the documents
carried (0), so a delivery that dropped every one of them passed every check. The index now publishes
`counts.stats_conflicts_not_delivered` and this check holds it at zero - and the test proves it goes red on the exact
case it exists for, because a guard that does not fire on the state it guards is not a guard.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts', 'feed_gate'))

import validate_feeds as V  # noqa: E402


def run(counts):
    res = {"errors": [], "warnings": [], "metrics": {}}
    rows = [("k1", {"has": {}, "absent": {}, "probed": True, "status": "finished"})]
    ctx = {"doc": {"counts": counts}, "now": None, "channels": ({}, {}, {})}
    V.check_match_details(res, rows, ctx)
    return res


def names(res, bucket="errors"):
    return [e["check"] for e in res[bucket]]


class AConflictThatDidNotArrive(unittest.TestCase):
    def test_a_dropped_conflict_goes_red_with_its_number(self):
        res = run({"stats_conflicts_recorded": 10, "stats_conflicts_published": 0,
                   "stats_conflicts_not_delivered": 10})
        self.assertIn("stats_conflicts_not_delivered", names(res))
        entry = [e for e in res["errors"] if e["check"] == "stats_conflicts_not_delivered"][0]
        self.assertEqual(entry["count"], 10)

    def test_every_conflict_delivered_is_green(self):
        res = run({"stats_conflicts_recorded": 10, "stats_conflicts_published": 10,
                   "stats_conflicts_not_delivered": 0})
        self.assertNotIn("stats_conflicts_not_delivered", names(res))

    def test_a_number_nobody_wrote_goes_red_too(self):
        res = run({})
        self.assertIn("stats_conflicts_not_delivered_unmeasured", names(res))

    def test_the_delivered_count_is_a_metric_even_when_it_matches(self):
        res = run({"stats_conflicts_recorded": 10, "stats_conflicts_published": 10,
                   "stats_conflicts_not_delivered": 0})
        self.assertIn("stats_conflicts_delivered", res["metrics"])


if __name__ == "__main__":
    unittest.main()
