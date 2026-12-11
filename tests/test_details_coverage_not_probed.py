#!/usr/bin/env python3
"""A block nobody asked for is not a defect, and the coverage counter says so.

`coverage` had three answers, and `not_probed` - the token a row carries when no page was read for its fixture
at all - fell into `missing`. Measured on the served index at 14:34:20Z: 134 rows carried `not_probed` on every
block (1340 cells) while `coverage_counts.missing` reported 134 per field, so the defect count was answering
"how many fixtures have a readable page", not "how many fields the build failed to answer". These tests hold the
fourth state: it is its own word in the block, its own count beside `missing`, and `missing` still catches the
reasons nothing explains.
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

    def test_the_other_three_answers_do_not_move(self):
        self.assertEqual(feed.field_state(True, None), "present")
        self.assertEqual(feed.field_state(False, "probed_empty"), "checked_absent")
        self.assertEqual(feed.field_state(False, "held_by_stop"), "missing")
        self.assertEqual(feed.field_state(False, None), "missing")

    def test_the_document_and_the_index_carry_the_same_word(self):
        doc = {"absent": {"venue": "not_probed", "referee": "probed_empty"}}
        self.assertEqual(feed.coverage_states(feed.field_coverage(doc)),
                         {"venue": "not_probed", "referee": "checked_absent", "round": "missing",
                          "coaches": "missing", "form": "missing", "h2h": "missing",
                          "stats": "missing", "goals": "missing", "teams": "missing", "players": "missing",
                          "table_full": "missing", "team_rating": "missing"})


class TheCounterKeepsThemApart(unittest.TestCase):
    def test_every_field_reports_the_four_answers(self):
        counts = feed.coverage_counts({})
        self.assertEqual(sorted(counts), ["coaches", "form", "goals", "h2h", "players", "referee", "round",
                                          "stats", "table_full", "team_rating", "teams", "venue"])
        for field, c in counts.items():
            self.assertEqual(sorted(c), ["checked_absent", "missing", "not_probed", "present"], field)
            self.assertEqual(sum(c.values()), 0, field)

    def test_a_row_nobody_read_is_not_counted_as_a_defect(self):
        # the shape of the 134: a page nobody read for the fixture, so every block says not_probed
        unread = row({f: "not_probed" for f in ("venue", "referee", "round", "coaches",
                                                "form", "h2h", "stats", "goals")})
        counts = feed.coverage_counts({"a": unread})
        self.assertEqual(counts["venue"], {"present": 0, "checked_absent": 0, "not_probed": 1, "missing": 0})

    def test_an_unexplained_row_is_still_a_defect(self):
        counts = feed.coverage_counts({"a": row({"venue": "missing"}), "b": row({})})
        self.assertEqual(counts["venue"], {"present": 0, "checked_absent": 0, "not_probed": 0, "missing": 2})

    def test_the_two_states_add_up_to_the_rows(self):
        rows = {"a": row({"venue": "not_probed"}), "b": row({"venue": "missing"}),
                "c": row({"venue": "present"}), "d": row({"venue": "checked_absent"})}
        counts = feed.coverage_counts(rows)["venue"]
        self.assertEqual(sum(counts.values()), 4)
        self.assertEqual(counts["not_probed"], 1)
        self.assertEqual(counts["missing"], 1)


if __name__ == "__main__":
    unittest.main()
