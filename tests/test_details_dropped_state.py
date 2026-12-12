#!/usr/bin/env python3
"""A field the build stopped publishing says why in a token the classifier can read.

Owner 2026-12-09 (parent 13:37): the dropped-field pass wrote the sentence itself into `absent`, and `field_state`
only reads tokens - so a row that said exactly why a field was gone was counted `missing`, "nothing states why".
Measured on the served index at 11:32Z: 7 rows (players 4, coaches 3) counted `missing` while the per-match file
for the same build said `checked_absent`. These tests hold the state to the vocabulary: a token in `absent`, the
sentence in `absent_reason`, and the index's coverage agreeing with the document's.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import build_match_details_feed as feed  # noqa: E402


def dropped(field, state):
    return {"absent": {field: state}, "dropped": {"fields": [field]}}


class ADroppedFieldKeepsARecognisedState(unittest.TestCase):
    def test_an_unknown_state_becomes_the_cycle_token_and_the_reason_keeps_the_sentence(self):
        row = dropped("players", "not_probed")
        self.assertEqual(feed.reclassify_dropped_fields(row), 1)
        self.assertEqual(row["absent"]["players"], "not_read_this_cycle")
        self.assertEqual(row["absent_reason"]["players"], feed.DROP_STATE_REASONS["not_read_this_cycle"])

    def test_the_sentence_is_never_written_into_the_state(self):
        # The state has to stay short enough to be a token: the classifier reads it, a reader does not.
        for state in ("not_probed", "no_source", "probed_empty", "", None):
            row = dropped("players", state)
            feed.reclassify_dropped_fields(row)
            self.assertLessEqual(len(str(row["absent"]["players"])), 40, state)
            self.assertNotEqual("missing", feed.field_state(False, row["absent"]["players"]), state)

    def test_the_index_coverage_agrees_with_the_match_document(self):
        # `no_source` is in UNKNOWN_STATES, so the pass rewrites it to `not_read_this_cycle`, and a read act is a
        # read statement - not `checked_absent`. This expectation said `checked_absent` and was red on origin/main
        # before the one-vocabulary change: it encoded the behaviour from before the read acts were separated out
        # (554 rows, 218 of them referee, were called the source's answer when nobody had read them). 2026-12-12
        # (parent): the word for this fact is `not_read_this_cycle`, its own state, no longer folded into
        # `not_probed` - the row says the fixture was read and this field's page was not. The invariant this test
        # is named for is that the index and the document agree, and they do.
        row = dropped("players", "no_source")
        row["has"] = {"players": False}
        feed.reclassify_dropped_fields(row)
        cov = feed.coverage_from_has(row["has"], row["absent"])
        self.assertEqual(cov["players"]["state"], "not_read_this_cycle")
        self.assertEqual(cov["players"]["state"], feed.field_state(False, row["absent"]["players"]))

    def test_a_recognised_state_keeps_its_own_reason(self):
        row = dropped("venue", "removed_unwitnessed")
        self.assertEqual(feed.reclassify_dropped_fields(row), 0)
        self.assertEqual(row["absent"]["venue"], "removed_unwitnessed")
        self.assertEqual(row["absent_reason"]["venue"], feed.DROP_STATE_REASONS["removed_unwitnessed"])

    def test_a_field_that_never_had_a_state_is_accounted_for_too(self):
        row = {"absent": {}, "dropped": {"fields": ["coaches"]}}
        feed.reclassify_dropped_fields(row)
        self.assertEqual(row["absent"]["coaches"], "not_read_this_cycle")
        self.assertIn("coaches", row["absent_reason"])


if __name__ == "__main__":
    unittest.main()
