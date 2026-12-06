#!/usr/bin/env python3
"""tests/test_canon_unresolved_flag.py - the flag is derived every cycle, never remembered.

RED   a row whose sides all carry an id but whose canon_unresolved is still true
RED   a row with an n: side and no canon_unresolved flag at all
GREEN the same rows once canon_unresolved_flag.reconcile has run over them
GREEN a row with canon null (postponed) keeps what it had and is reported as unreadable

Run: python3 -m unittest tests.test_canon_unresolved_flag -v   (stdlib only, no network)
"""
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import canon_unresolved_flag as cuf  # noqa: E402


def load(name):
    p = os.path.join(ROOT, name)
    if not os.path.exists(p):
        return None
    with open(p, encoding="utf-8") as fh:
        return json.load(fh)


class Derive(unittest.TestCase):
    def test_resolved_row_clears_the_flag(self):
        row = {"match_key": "2026-12-06|13:30|ys:8593|ys:9908",
               "canon": "2026-12-06T11:30:00Z|ys:8593|ys:9908", "canon_unresolved": True}
        self.assertEqual(cuf.reconcile(row), (True, False))

    def test_open_side_sets_the_flag(self):
        row = {"match_key": "k", "canon": "2026-12-06T13:00:00Z|n:بازل|n:سيرفيت"}
        self.assertEqual(cuf.reconcile(row), (False, True))

    def test_half_resolved_row_is_still_unresolved(self):
        row = {"match_key": "k", "canon": "2026-12-06T14:05:00Z|ys:10204|n:نيوكاسل",
               "canon_unresolved": True}
        self.assertEqual(cuf.reconcile(row), (True, True))

    def test_any_id_kind_counts_as_resolved(self):
        row = {"match_key": "k", "canon": "2026-12-06T16:00:00Z|fm:1799393|ys:101668",
               "canon_unresolved": True}
        self.assertEqual(cuf.reconcile(row), (True, False))

    def test_missing_canon_is_not_decided(self):
        row = {"match_key": "k", "canon": None, "canon_unresolved": None}
        self.assertIsNone(cuf.reconcile(row))


class PublishedFile(unittest.TestCase):
    def setUp(self):
        self.doc = load("match_channels.json")
        if self.doc is None:
            self.skipTest("match_channels.json not present")
        self.rows = cuf.rows_of(self.doc)

    def test_no_row_is_flagged_with_all_sides_resolved(self):
        bad = [r.get("match_key") for r in self.rows
               if cuf.reconcile(r) and cuf.reconcile(r) == (True, False)]
        self.assertEqual(bad, [], "%d row(s) carry canon_unresolved:true with every side resolved" % len(bad))

    def test_no_open_row_misses_the_flag(self):
        bad = [r.get("match_key") for r in self.rows
               if cuf.reconcile(r) and cuf.reconcile(r) == (False, True)]
        self.assertEqual(bad, [], "%d row(s) still have an n: side and no flag" % len(bad))

    def test_reconcile_is_idempotent(self):
        moves = []
        for r in self.rows:
            res = cuf.reconcile(r)
            if res and res[0] != res[1]:
                r["canon_unresolved"] = res[1]
                moves.append(r.get("match_key"))
        again = [r.get("match_key") for r in self.rows
                 if cuf.reconcile(r) and cuf.reconcile(r)[0] != cuf.reconcile(r)[1]]
        self.assertEqual(again, [], "second pass still moves %d row(s)" % len(again))


if __name__ == "__main__":
    unittest.main(verbosity=2)
