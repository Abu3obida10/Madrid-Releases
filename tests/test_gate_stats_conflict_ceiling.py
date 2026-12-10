#!/usr/bin/env python3
"""A disagreeing stat field is a debt of known size: the gate counts it, and the ceiling only moves in a commit.

Owner 2026-12-08 (parent 07:58): nothing in the tree read `status: conflict` on a stat row. The row keeps the FotMob
value with `disagreement: true` and both values in sources[] - a documented decision - so the row is not changed and
the number is what gets read. An increase fails, and so does a decrease that leaves the constant behind.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, 'scripts', 'feed_gate'))

import validate_feeds as g  # noqa: E402


def res():
    return {"errors": [], "warnings": [], "metrics": {}, "sets": {}}


def rows_with(n_conflict, n_ok=4):
    # `state` is carried because every real row carries one and the row-state guard reads it: a fixture without it
    # would be a row from a writer nobody described, which is a finding in its own right.
    rows = []
    for i in range(n_ok):
        rows.append(("k%d" % i, {"state": "finished",
                                 "stats": [{"key": "possession", "status": "verified", "home": 1, "away": 2}]}))
    for i in range(n_conflict):
        rows.append(("c%d" % i, {"state": "finished",
                                 "stats": [{"key": "corners", "status": "conflict", "home": 1, "away": 2,
                                            "disagreement": True}]}))
    return rows


class ConflictCeiling(unittest.TestCase):
    def test_the_recorded_number_is_clean_and_counted(self):
        r = res()
        g.check_match_stats(r, rows_with(g.STATS_CONFLICT_CEILING), {})
        self.assertEqual(r["errors"], [])
        self.assertEqual(r["metrics"]["stats_conflict_fields"]["count"], g.STATS_CONFLICT_CEILING)

    def test_one_more_than_the_baseline_is_named_and_does_not_stop_the_run(self):
        # Owner 2026-12-08 (parent 16:54): the count reports in both directions. One new disagreement between two
        # sites on one field is not a reason for the TV to keep showing yesterday's table.
        r = res()
        g.check_match_stats(r, rows_with(g.STATS_CONFLICT_CEILING + 1), {})
        self.assertEqual([e["check"] for e in r["errors"]], ["stats_conflict_up"])
        self.assertFalse(g.is_blocking("stats_conflict_up"))
        self.assertEqual(g.gate_verdict({"match_stats.json": r}, [])["ok"], True)

    def test_a_drop_reports_and_does_not_stop_the_run(self):
        # Owner 2026-12-08 (parent 16:44): the falling half reports. It still names itself so the constant comes
        # down in a commit that says why, but it no longer turns a file that got better into a blocked publish.
        r = res()
        g.check_match_stats(r, rows_with(g.STATS_CONFLICT_CEILING - 1), {})
        self.assertEqual([e["check"] for e in r["errors"]], ["stats_conflict_ceiling_stale"])
        self.assertFalse(g.is_blocking("stats_conflict_ceiling_stale"))
        self.assertEqual(g.gate_verdict({"match_stats.json": r}, [])["ok"], True)

    def test_the_ceiling_is_the_number_measured_on_the_served_file(self):
        # 58 at 2026-12-08T14:42:27Z, 59 after the first rise, 60 at 2026-12-10T00:43:18Z - and 5 at
        # 2026-12-10T03:57:17Z on the served file, which is what the gate counts now. The ceiling follows the
        # file: at 60 it fired its own "lower me" line in 42 of the last 50 runs and nobody could act on it.
        self.assertEqual(g.STATS_CONFLICT_CEILING, 5)

    def test_a_conflict_kept_under_stats_conflicts_is_still_counted(self):
        # the value leaves `stats`; the disagreement does not leave the file. A counter that read only `stats`
        # would report 60 -> 0 here and call it resolved.
        rows = []
        for i in range(g.STATS_CONFLICT_CEILING):
            rows.append(("c%d" % i, {"state": "finished",
                                     "stats": [{"key": "possession", "status": "verified", "home": 1, "away": 2}],
                                     "stats_conflicts": [{"key": "shots", "home": 26, "away": 6,
                                                           "disagreement": True,
                                                           "sources": [{"source": "FotMob", "home": 26, "away": 6},
                                                                       {"source": "YSscores", "home": 6,
                                                                        "away": 26}]}]}))
        r = res()
        g.check_match_stats(r, rows, {})
        self.assertEqual(r["metrics"]["stats_conflict_fields"]["count"], g.STATS_CONFLICT_CEILING)
        self.assertEqual(r["errors"], [])
        self.assertEqual(len(r["sets"]["metric:stats_field_conflict_rows"]), g.STATS_CONFLICT_CEILING)
