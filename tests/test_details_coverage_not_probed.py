#!/usr/bin/env python3
"""A block nobody asked for is not a defect, and the coverage counter says so.

`coverage` had three answers, and `not_probed` - the token a row carries when no page was read for its fixture
at all - fell into `missing`. Measured on the served index at 14:34:20Z: 134 rows carried `not_probed` on every
block (1340 cells) while `coverage_counts.missing` reported 134 per field, so the defect count was answering
"how many fixtures have a readable page", not "how many fields the build failed to answer". These tests hold the
fourth state: it is its own word in the block, its own count beside `missing`, and `missing` still catches the
reasons nothing explains.

2026-12-12 (parent): a fifth word, `not_read_this_cycle`. It was counted inside `not_probed`, and the merged column
read as "no page was read for these fixtures" when 211 of the 234 referee rows on the served index (12:26:50Z) were
the other fact: the fixture was read and the referee's page was not. The tests below hold the split, and one of them
holds the decision the merge was undoing: `not_read_this_cycle` is never `checked_absent`.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import build_match_details_feed as feed  # noqa: E402


def row(states):
    """An index row as the builder publishes it: one word per block."""
    return {"coverage": dict(states)}


class APageNobodyReadIsItsOwnState(unittest.TestCase):
    def test_not_probed_is_not_missing(self):
        self.assertEqual(feed.field_state(False, "not_probed"), "not_probed")

    def test_the_other_answers_do_not_move(self):
        self.assertEqual(feed.field_state(True, None), "present")
        self.assertEqual(feed.field_state(False, "probed_empty"), "checked_absent")
        self.assertEqual(feed.field_state(False, "held_by_stop"), "missing")
        self.assertEqual(feed.field_state(False, None), "missing")
        # 2026-12-12: the fixture was read and this field's page was not - its own word, and never the source's
        # answer. Filing it as checked_absent says "the source was asked and said no" about a page nobody opened.
        self.assertEqual(feed.field_state(False, "not_read_this_cycle"), "not_read_this_cycle")
        self.assertNotEqual(feed.field_state(False, "not_read_this_cycle"), "checked_absent")
        # the rest of the read-act family still means "never asked for": a read that failed, a budget that ran out
        self.assertEqual(feed.field_state(False, "read_failed"), "not_probed")
        self.assertEqual(feed.field_state(False, "not_in_centre"), "not_probed")

    def test_the_document_and_the_index_carry_the_same_word(self):
        doc = {"absent": {"venue": "not_probed", "referee": "probed_empty"}}
        self.assertEqual(feed.coverage_states(feed.field_coverage(doc)),
                         {"venue": "not_probed", "referee": "checked_absent", "round": "missing",
                          "coaches": "missing", "form": "missing", "h2h": "missing",
                          "stats": "missing", "goals": "missing", "teams": "missing", "players": "missing",
                          "table_full": "missing"})


class TheCounterKeepsThemApart(unittest.TestCase):
    def test_every_field_reports_the_five_answers(self):
        counts = feed.coverage_counts({})
        self.assertEqual(sorted(counts), ["coaches", "form", "goals", "h2h", "players", "referee", "round",
                                          "stats", "table_full", "teams", "venue"])
        for field, c in counts.items():
            self.assertEqual(sorted(c), ["checked_absent", "missing", "not_probed", "not_read_this_cycle",
                                         "present"], field)
            self.assertEqual(sum(c.values()), 0, field)

    def test_a_row_nobody_read_is_not_counted_as_a_defect(self):
        # the shape of the 134: a page nobody read for the fixture, so every block says not_probed
        unread = row({f: "not_probed" for f in ("venue", "referee", "round", "coaches",
                                                "form", "h2h", "stats", "goals")})
        counts = feed.coverage_counts({"a": unread})
        self.assertEqual(counts["venue"], {"present": 0, "checked_absent": 0, "not_read_this_cycle": 0,
                                           "not_probed": 1, "missing": 0})

    def test_an_unexplained_row_is_still_a_defect(self):
        counts = feed.coverage_counts({"a": row({"venue": "missing"}), "b": row({})})
        self.assertEqual(counts["venue"], {"present": 0, "checked_absent": 0, "not_read_this_cycle": 0,
                                           "not_probed": 0, "missing": 2})

    def test_the_states_add_up_to_the_rows(self):
        rows = {"a": row({"venue": "not_probed"}), "b": row({"venue": "missing"}),
                "c": row({"venue": "present"}), "d": row({"venue": "checked_absent"}),
                "e": row({"venue": "not_read_this_cycle"})}
        counts = feed.coverage_counts(rows)["venue"]
        self.assertEqual(sum(counts.values()), 5)
        self.assertEqual(counts["not_probed"], 1)
        self.assertEqual(counts["not_read_this_cycle"], 1)
        self.assertEqual(counts["missing"], 1)


class TheTwoNotReadColumnsStayApart(unittest.TestCase):
    """The 2026-12-12 split: the counter, the buckets a reader takes `unknown` from, and the share table."""

    def test_the_counter_separates_them(self):
        rows = {"a": row({"referee": "not_read_this_cycle"}), "b": row({"referee": "not_read_this_cycle"}),
                "c": row({"referee": "not_probed"})}
        counts = feed.coverage_counts(rows)["referee"]
        self.assertEqual(counts["not_read_this_cycle"], 2)
        self.assertEqual(counts["not_probed"], 1)
        self.assertEqual(sum(counts.values()), 3)

    def test_unknown_keeps_only_the_rows_nothing_was_read_for(self):
        # referee went 234 -> 23 in this column on the served index: `unknown` must fall to the literal not_probed
        # rows plus the unexplained ones, not stay at the merged total
        rows = {"a": row({"referee": "not_read_this_cycle"}), "b": row({"referee": "not_probed"}),
                "c": row({"referee": "missing"})}
        buckets = feed.coverage_buckets(rows)["referee"]
        self.assertEqual(buckets["unknown"], 2)
        self.assertEqual(buckets["not_read_this_cycle"], 1)
        self.assertEqual(sum(buckets.values()), 3)

    def test_the_share_table_keeps_the_total_and_names_the_split(self):
        counts = feed.coverage_counts({"a": row({"referee": "not_read_this_cycle"}),
                                       "b": row({"referee": "not_probed"})})
        entry = feed.fields_coverage(counts, 2)["referee"]
        self.assertEqual(entry["not_read"], 2)
        self.assertEqual(entry["not_read_this_cycle"], 1)
        self.assertEqual(entry["not_probed"], 1)
        self.assertEqual(entry["total"], 2)


if __name__ == "__main__":
    unittest.main()
