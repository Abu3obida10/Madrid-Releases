#!/usr/bin/env python3
"""Every counter the centre publishes about its own population counts the rows it actually publishes.

On the 2026-12-09T17:07:31Z build the centre published 1063 rows while two of its own counters still said 1064:
`kickoff_origins.by_kind` summed to 1064 and `follow_filter.counts.rows` said 1064. One row - كيرات x كرايوفا,
2026-12-10T15:30:00Z|ys:8037|ys:480286 - was held back by a row check after both counters had been computed, so the
file described a population it no longer held. A counter that disagrees with the rows is worse than a missing one:
every later check builds on it, and the row it counts is invisible.

This reads the published file, so it fails on that build and passes on the one before it.
"""
import json
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CENTRE = os.environ.get("MATCH_CENTER_PATH") or os.path.join(ROOT, "match_center.json")


def load():
    with open(CENTRE, encoding="utf-8") as fh:
        return json.load(fh)


class TheCountersCountTheRows(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not os.path.exists(CENTRE):
            raise unittest.SkipTest("no match_center.json in this tree")
        cls.doc = load()
        cls.rows = len(cls.doc.get("matches") or [])

    def test_by_kind_sums_to_the_published_rows(self):
        origins = self.doc.get("kickoff_origins") or {}
        by_kind = origins.get("by_kind")
        self.assertIsInstance(by_kind, dict, "kickoff_origins.by_kind is the counter under test")
        total = sum(by_kind.values())
        self.assertEqual(total, self.rows,
                         "kickoff_origins.by_kind sums to %d while the file publishes %d rows (%s)"
                         % (total, self.rows, ", ".join("%s=%s" % (k, v) for k, v in sorted(by_kind.items()))))

    def test_follow_filter_rows_is_the_published_rows(self):
        ff = self.doc.get("follow_filter") or {}
        counted = (ff.get("counts") or {}).get("rows")
        self.assertIsInstance(counted, int, "follow_filter.counts.rows is the counter under test")
        self.assertEqual(counted, self.rows,
                         "follow_filter.counts.rows says %d while the file publishes %d rows"
                         % (counted, self.rows))

    def test_the_follow_split_adds_up_to_the_same_total(self):
        counts = (self.doc.get("follow_filter") or {}).get("counts") or {}
        parts = (counts.get("followed"), counts.get("not_followed"), counts.get("unclassified"))
        if any(p is None for p in parts):
            self.skipTest("this file carries no follow split")
        self.assertEqual(sum(parts), self.rows,
                         "followed+not_followed+unclassified = %d while the file publishes %d rows"
                         % (sum(parts), self.rows))


if __name__ == "__main__":
    unittest.main()
