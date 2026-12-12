#!/usr/bin/env python3
"""A record a lane wrote as prose becomes a page and a read time, once, on the row it belongs to.

Owner 2026-12-09 (parent 13:08): 68 of the 71 `unrecorded` rows have no page behind them anywhere and stay
`unrecorded` - that is the honest word. Three of them do: the channels row's `kickoff_source` prose names the page
("ysscores match page 6050107") and the time it was read ("read 2026-12-07 06:31Z"), and `record_source` moves that
sentence to `kickoff_source_note` because the field may not carry prose. So a row with a real read behind it
published `unrecorded`. `data/kickoff_record_repairs.json` is that sentence transcribed once; these tests hold the
transcription to the row it lands on, and hold the refusals.
"""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import build_match_center as centre  # noqa: E402
import kickoff_policy as policy  # noqa: E402

KEY = "2026-12-07|18:15|ys:101614|ys:102145"
VALUE = "2026-12-07T18:15:00Z"


def shipped():
    return centre.load_kickoff_record_repairs(os.path.join(ROOT, "data", "kickoff_record_repairs.json"))


class TheShippedFile(unittest.TestCase):
    def test_every_entry_names_a_page_a_read_time_and_a_value(self):
        reps = shipped()
        # Pipeline parent 2026-12-11: the count here was typed as 3, and the file grew to 6 when the kickoff work
        # transcribed three more prose sentences today. A typed count turns every legitimate addition into a red and
        # says nothing about the entry that was added. What is pinned is the file's own list: every entry survived the
        # load (none dropped as half-transcribed) and every entry carries its page, its read time and its value.
        with open(os.path.join(ROOT, "data", "kickoff_record_repairs.json"), encoding="utf-8") as f:
            listed = [r for r in (json.load(f).get("repairs") or []) if isinstance(r, dict)]
        self.assertTrue(listed, "the shipped file names no repair at all")
        self.assertEqual(len(reps), len(listed), sorted(reps))
        for key, e in reps.items():
            self.assertTrue(e["read_at_utc"].endswith("Z"), key)
            self.assertTrue(e["value_utc"].endswith("Z"), key)
            if e["kind"] == "restore_time":
                # 2026-12-12: a restored time is not a page read, so it does not name a match page - it names the
                # value the row carries now, which is what makes the repair fire on that row and no other. That is
                # a stricter condition than a page, not a weaker one: an entry without it never moves a time.
                self.assertTrue(str(e.get("wrong_value_utc") or "").endswith("Z"), key)
                self.assertNotEqual(e["wrong_value_utc"], e["value_utc"], key)
                continue
            self.assertTrue(e["url"].lower().startswith("https://www.ysscores.com/ar/match/"), key)
            self.assertEqual(e["kind"], "own_read", key)

    def test_a_half_transcribed_entry_is_dropped_not_applied(self):
        doc = {"repairs": [
            {"match_key": "a|b|c", "url": "https://example.test/x", "read_at_utc": "2026-12-07T06:00:00Z"},
            {"match_key": "d|e|f", "url": "not-a-url", "read_at_utc": "2026-12-07T06:00:00Z",
             "value_utc": VALUE},
            {"match_key": "", "url": "https://example.test/y", "read_at_utc": "2026-12-07T06:00:00Z",
             "value_utc": VALUE},
        ]}
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as fh:
            json.dump(doc, fh)
            path = fh.name
        try:
            self.assertEqual(centre.load_kickoff_record_repairs(path), {})
        finally:
            os.unlink(path)


class TheRepairLandsOnItsRow(unittest.TestCase):
    def test_a_row_with_no_record_and_the_matching_time_gets_one(self):
        row = {"match_key": KEY, "kickoff_utc": VALUE}
        counts = centre.apply_kickoff_record_repairs([row], shipped())
        self.assertEqual(counts["applied"], 1, counts)
        entry = row["kickoff_sources"][0]
        self.assertEqual(entry["url"], "https://www.ysscores.com/ar/match/6050107/x")
        self.assertEqual(entry["read_at_utc"], "2026-12-07T06:31:00Z")
        self.assertEqual(entry["value_utc"], VALUE)

    def test_the_repaired_row_then_names_a_page_as_its_source(self):
        row = {"match_key": KEY, "kickoff_utc": VALUE}
        centre.apply_kickoff_record_repairs([row], shipped())
        self.assertEqual(policy.record_source(row), policy.KIND_OWN_READ)
        self.assertEqual(row["kickoff_source"], "https://www.ysscores.com/ar/match/6050107/x")
        self.assertEqual(row["kickoff_source_read_at"], "2026-12-07T06:31:00Z")
        self.assertEqual(policy.source_kind_conflicts([row]), [])

    def test_a_row_carrying_an_empty_source_field_gets_the_page(self):
        # The served shape: record_source already moved this row's prose to kickoff_source_note and left
        # kickoff_source holding None. Filling only the sources list would leave the kind breaking its own rule.
        row = {"match_key": KEY, "kickoff_utc": VALUE, "kickoff_source": None,
               "kickoff_source_note": "ysscores match page 6050107 ... (read 2026-12-07 06:31Z)"}
        centre.apply_kickoff_record_repairs([row], shipped())
        self.assertEqual(policy.record_source(row), policy.KIND_OWN_READ)
        self.assertEqual(row["kickoff_source"], "https://www.ysscores.com/ar/match/6050107/x")
        self.assertEqual(row["kickoff_source_read_at"], "2026-12-07T06:31:00Z")
        self.assertEqual(policy.source_kind_conflicts([row]), [])

    def test_a_row_that_already_has_a_record_is_not_overwritten(self):
        row = {"match_key": KEY, "kickoff_utc": VALUE,
               "kickoff_sources": [{"kind": "listing_read", "url": "https://example.test/listing",
                                    "read_at_utc": "2026-12-01T00:00:00Z", "value_utc": VALUE}]}
        counts = centre.apply_kickoff_record_repairs([row], shipped())
        self.assertEqual(counts["applied"], 0, counts)
        self.assertEqual(counts["skipped_already_recorded"], 1, counts)
        self.assertEqual(row["kickoff_sources"][0]["url"], "https://example.test/listing")

    def test_a_row_carrying_the_repair_from_an_earlier_build_is_counted_apart(self):
        # prev_doc carries the entry forward, so the next build applies nothing - but the row does carry the repair,
        # and a counter that called that "already recorded" would read as if the repair had never worked.
        row = {"match_key": KEY, "kickoff_utc": VALUE,
               "kickoff_sources": [{"kind": "own_read", "url": "https://www.ysscores.com/ar/match/6050107/x",
                                    "read_at_utc": "2026-12-07T06:31:00Z", "value_utc": VALUE,
                                    "repaired_from_prose": True}]}
        counts = centre.apply_kickoff_record_repairs([row], shipped())
        self.assertEqual(counts["applied"], 0, counts)
        self.assertEqual(counts["carried_repaired"], 1, counts)
        self.assertEqual(counts["skipped_already_recorded"], 0, counts)

    def test_a_row_whose_time_moved_is_not_given_this_page(self):
        # The page was read for 18:15; a row now publishing 19:00 did not get its time there.
        row = {"match_key": KEY, "kickoff_utc": "2026-12-07T19:00:00Z"}
        counts = centre.apply_kickoff_record_repairs([row], shipped())
        self.assertEqual(counts["applied"], 0, counts)
        self.assertEqual(counts["skipped_value_differs"], 1, counts)
        self.assertFalse(row.get("kickoff_sources"))
        self.assertEqual(policy.record_source(row), policy.KIND_UNRECORDED)

    def test_an_entry_with_no_row_in_the_file_is_counted(self):
        counts = centre.apply_kickoff_record_repairs([{"match_key": "elsewhere", "kickoff_utc": VALUE}], shipped())
        self.assertEqual(counts["applied"], 0, counts)
        # one row in the file and every shipped entry under another key: each entry is counted as having no row, so
        # the number is the file's length, not a number typed here. A typed 3 stopped being true when the file grew.
        self.assertEqual(counts["skipped_no_row"], len(shipped()), counts)


if __name__ == "__main__":
    unittest.main()
