#!/usr/bin/env python3
"""A row may not say a block is there and that it is not, in the same file.

`coverage` was computed from the row's `has` claim before the pass that re-reads that claim off the document, so a
row whose claim outlived its block kept publishing `coverage.players: present` beside `has.players: false`.
Measured on the served index at 2026-12-12T12:26:50Z: 43 cells, example `2026-12-12|19:00|ys:101633|ys:102134`, every
one of them a players block the document does not carry. `players` is not one of the eight fields the gate counts, so
no counter reported it.

The pass now recomputes the states off the corrected claim, in the same loop, and these tests run it.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import build_match_details_feed as feed  # noqa: E402


def document(players=False):
    doc = {"home_ar": "ليفربول", "away_ar": "ليدز"}
    if players:
        doc["players"] = {"home": {"stars": [{"name_ar": "محمد صلاح"}]}, "away": {"stars": []}}
    return doc


def row(players_present, coverage_state="present"):
    return {"has": {"players": players_present}, "coverage": {"players": coverage_state}}


class AClaimThatOutlivedItsBlock(unittest.TestCase):
    def test_the_state_is_read_off_the_corrected_claim(self):
        rows = {"k": row(True)}
        docs = {"k": document(players=False)}
        result = feed.correct_has_from_the_document(rows, docs)
        self.assertFalse(rows["k"]["has"]["players"])
        self.assertEqual("not_read_this_cycle", rows["k"]["coverage"]["players"],
                         "a row with no players block may not publish coverage.players: present")
        self.assertEqual(1, result["corrected"])
        self.assertEqual(1, result["reasons_written"])
        self.assertEqual(1, result["coverage_recomputed"])

    def test_a_row_that_carries_its_block_is_left_alone(self):
        rows = {"k": row(True)}
        docs = {"k": document(players=True)}
        result = feed.correct_has_from_the_document(rows, docs)
        self.assertTrue(rows["k"]["has"]["players"])
        self.assertEqual("present", rows["k"]["coverage"]["players"])
        self.assertEqual(0, result["corrected"])
        self.assertEqual(0, result["coverage_recomputed"])

    def test_a_block_the_document_carries_and_the_row_denies_comes_back(self):
        # the other direction, so the pass is not a one-way ratchet
        rows = {"k": row(False, "not_read_this_cycle")}
        docs = {"k": document(players=True)}
        feed.correct_has_from_the_document(rows, docs)
        self.assertTrue(rows["k"]["has"]["players"])
        self.assertEqual("present", rows["k"]["coverage"]["players"])

    def test_a_row_with_no_document_is_not_touched(self):
        rows = {"k": row(True)}
        result = feed.correct_has_from_the_document(rows, {})
        self.assertTrue(rows["k"]["has"]["players"])
        self.assertEqual("present", rows["k"]["coverage"]["players"])
        self.assertEqual(0, result["corrected"])

    def test_the_mismatch_counter_is_measured_before_the_correction(self):
        rows = {"k": row(True)}
        result = feed.correct_has_from_the_document(rows, {"k": document(players=False)})
        self.assertEqual(1, result["mismatches"]["count"])
        self.assertEqual({"players": 1}, dict(result["mismatches"]["by_field"]))


if __name__ == "__main__":
    unittest.main()
