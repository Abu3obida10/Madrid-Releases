#!/usr/bin/env python3
"""A row may not publish a state its own has and absent maps contradict, and the build fixes the cell.

The coverage word is derived from `has` and `absent`, so a disagreement between them is not a judgement call. On the
served index at 2026-12-12T12:26:50Z there were 44 such cells: 43 `players` published `present` beside
`has.players: false` (example `2026-12-12|19:00|ys:101633|ys:102134`), because the states were computed before the
pass that re-reads the claim off the document. The cause is fixed in the builder; this guard is what keeps it fixed,
and it asks about every field in the vocabulary, not only the eight the gate counts.

A cell the row does not carry at all counts too: the states are written for every field, so a missing one is the same
defect seen from the other side.

It rewrites rather than refuses, because the truth is computable and a refusal stops 1,062 correct rows to report one
that is not. The count is what a person chases, and these tests hold both the count and the rewrite.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import build_match_details_feed as feed  # noqa: E402


def row(coverage, has=None, absent=None):
    r = {"coverage": dict(coverage)}
    if has is not None:
        r["has"] = dict(has)
    if absent is not None:
        r["absent"] = dict(absent)
    return r


def full(**overrides):
    """A row that agrees with itself on every field, so a test can break exactly one cell."""
    cov = {f: "missing" for f in feed.COVERAGE_FIELDS}
    cov.update(overrides)
    return cov


class ACellThatContradictsItsOwnRow(unittest.TestCase):
    def test_the_players_cell_that_started_this(self):
        # the exact shape on the served index: published present, has false, and the reason says nobody read it
        rows = {"k": row(full(players="present"), has={"players": False},
                         absent={"players": "not_read_this_cycle"})}
        found = feed.coverage_vs_has_mismatches(rows)
        self.assertEqual(1, found["count"])
        self.assertEqual(1, found["corrected"])
        self.assertEqual({"players": 1}, found["by_field"])
        self.assertIn("k players", found["examples"][0])
        self.assertEqual("not_read_this_cycle", rows["k"]["coverage"]["players"],
                         "the cell is rewritten from the maps, so the row cannot contradict itself")

    def test_a_row_that_agrees_with_itself_is_clean(self):
        rows = {"k": row(full(players="not_read_this_cycle"), has={"players": False},
                         absent={"players": "not_read_this_cycle"})}
        self.assertEqual(0, feed.coverage_vs_has_mismatches(rows)["count"])

    def test_a_value_and_a_reason_for_its_absence_is_a_contradiction(self):
        rows = {"k": row(full(referee="not_probed"), has={"referee": True}, absent={})}
        found = feed.coverage_vs_has_mismatches(rows)
        self.assertEqual(1, found["count"])
        self.assertEqual({"referee": 1}, found["by_field"])
        self.assertEqual("present", rows["k"]["coverage"]["referee"])

    def test_a_field_the_row_does_not_carry_is_counted(self):
        cov = full()
        cov.pop("h2h")
        rows = {"k": row(cov)}
        self.assertEqual(1, feed.coverage_vs_has_mismatches(rows)["count"])
        self.assertEqual("missing", rows["k"]["coverage"]["h2h"])

    def test_every_field_is_asked_not_only_the_eight_the_gate_counts(self):
        # the guard this one replaces walked COVERAGE_GATED_FIELDS, so a `players` or `table_full` cell could
        # contradict itself for as long as it liked
        outside_the_gate = [f for f in feed.COVERAGE_FIELDS if f not in feed.COVERAGE_GATED_FIELDS]
        self.assertTrue(outside_the_gate, "the gate's list is narrower than the vocabulary")
        for field in outside_the_gate:
            with self.subTest(field=field):
                rows = {"k": row(full(**{field: "present"}), has={field: False},
                                 absent={field: "not_read_this_cycle"})}
                self.assertEqual(1, feed.coverage_vs_has_mismatches(rows)["count"], field)


if __name__ == "__main__":
    unittest.main()
