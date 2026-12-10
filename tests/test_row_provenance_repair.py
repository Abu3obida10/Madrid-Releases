"""The lane writes the record of a change, and the repair clears the ones it did not.

Pipeline parent 2026-12-10 (0224): every test here pins one of the four records the repair lane clears, and pins it
where the defect is written rather than where it is published - the re-key that lands a row on a key it had already
retired, the correction that leaves a time behind with nothing saying so, the applier that dropped the record, and the
contract lane that wrote a null. The last test runs the repair itself and pins that a second run finds nothing.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import apply_channel_key_repair            # noqa: E402
import apply_match_channels_patch          # noqa: E402
import apply_kickoff_contract              # noqa: E402
import kickoff_reread_worker               # noqa: E402

REPAIR = os.path.join(ROOT, "scripts", "repair_row_provenance.py")


def key_of(entry):
    return entry.get("key") if isinstance(entry, dict) else entry


class TheRekeyDropsItsOwnRetirement(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.row = {"match_key": "2026-12-10|20:00|ys:1|ys:2", "date": "2026-12-10",
                    "kickoff_utc": "2026-12-10T20:00:00Z", "canon": "|ys:1|ys:2",
                    "rejected_legacy_keys": [{"key": "2026-12-10|17:45|ys:1|ys:2",
                                              "why": "retired by a kickoff correction to 2026-12-10T20:00:00Z"}]}
        with open(os.path.join(self.tmp, "match_channels.json"), "w") as f:
            json.dump({"matches": [self.row]}, f)
        with open(os.path.join(self.tmp, "match_center.json"), "w") as f:
            json.dump({"matches": [{"match_key": "2026-12-10|20:00|ys:1|ys:2"}]}, f)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_the_row_stops_calling_its_own_live_key_dead(self):
        patch = {"ops": [{"old_key": "2026-12-10|20:00|ys:1|ys:2", "new_key": "2026-12-10|17:45|ys:1|ys:2"}]}
        res = apply_channel_key_repair.apply(patch, self.tmp)
        self.assertEqual(1, res["moved"])
        row = json.load(open(os.path.join(self.tmp, "match_channels.json")))["matches"][0]
        self.assertEqual("2026-12-10|17:45|ys:1|ys:2", row["match_key"])
        self.assertNotIn("2026-12-10|17:45|ys:1|ys:2",
                         [key_of(j) for j in (row.get("rejected_legacy_keys") or [])])
        self.assertEqual("2026-12-10|20:00|ys:1|ys:2", row["rekeyed_from"])


class TheCorrectionLeavesItsTimeBehind(unittest.TestCase):

    def test_the_row_says_what_time_it_left(self):
        patch = kickoff_reread_worker.correction_patch({
            "retired_key": "2026-12-10|17:45|ys:1|ys:2",
            "new_key": "2026-12-10|19:45|ys:1|ys:2",
            "kickoff_utc": "2026-12-10T19:45:00Z",
            "entry": {"url": "https://example.test/day", "read_at_utc": "2026-12-10T06:00:00Z",
                      "value_utc": "2026-12-10T19:45:00Z", "kind": "listing_read"},
            "date": "2026-12-10",
            "reason": "restored_from_source",
            "row_sources": [],
        })
        row = patch["corrections"][0]["row"]
        self.assertEqual("2026-12-10T17:45:00Z", row["kickoff_corrected_from"])
        self.assertEqual("https://example.test/day", row["kickoff_corrected_source"])
        self.assertIn("2026-12-10T17:45:00Z", row["kickoff_corrected_note"])

    def test_a_read_that_states_another_time_is_kept_as_the_refusal_it_is(self):
        other = {"url": "https://example.test/old", "read_at_utc": "2026-12-09T05:06:09Z",
                 "value_utc": "2026-12-10T21:45:00Z"}
        patch = kickoff_reread_worker.correction_patch({
            "retired_key": "2026-12-10|17:45|ys:1|ys:2",
            "new_key": "2026-12-10|19:45|ys:1|ys:2",
            "kickoff_utc": "2026-12-10T19:45:00Z",
            "entry": {"url": "https://example.test/day", "read_at_utc": "2026-12-10T06:00:00Z",
                      "value_utc": "2026-12-10T19:45:00Z", "kind": "listing_read"},
            "date": "2026-12-10", "reason": "restored_from_source", "row_sources": [other],
        })
        row = patch["corrections"][0]["row"]
        self.assertEqual(other, row["kickoff_conflict"]["rejected_reading"])
        self.assertEqual("2026-12-10T19:45:00Z", row["kickoff_conflict"]["kept_time_utc"])


class TheApplierCarriesTheRecord(unittest.TestCase):

    def test_a_corrected_time_arrives_with_the_value_it_left(self):
        feed = {"matches": [{"match_key": "2026-12-10|17:45|ys:1|ys:2", "date": "2026-12-10",
                             "kickoff_utc": "2026-12-10T17:45:00Z", "canon": "|ys:1|ys:2"}]}
        patch = {"corrections": [{
            "retired_key": "2026-12-10|17:45|ys:1|ys:2", "new_key": "2026-12-10|19:45|ys:1|ys:2",
            "row": {"match_key": "2026-12-10|19:45|ys:1|ys:2", "date": "2026-12-10",
                    "kickoff_utc": "2026-12-10T19:45:00Z", "kickoff_gmt": "19:45",
                    "kickoff_corrected_from": "2026-12-10T17:45:00Z",
                    "kickoff_corrected_source": "https://example.test/day",
                    "kickoff_policy": "restored_from_source", "kickoff_state": "single_source"}}]}
        res = apply_match_channels_patch.apply_patch(feed, patch)
        self.assertEqual([], res["problems"])
        self.assertEqual("2026-12-10T17:45:00Z", feed["matches"][0]["kickoff_corrected_from"])
        self.assertEqual("https://example.test/day", feed["matches"][0]["kickoff_corrected_source"])


class TheContractLaneWritesNoNull(unittest.TestCase):

    def test_a_row_with_no_old_time_records_nothing(self):
        row = {"match_key": "2026-12-10|17:45|ys:1|ys:2", "date": "2026-12-10",
               "kickoff_utc": None, "canon": "|ys:1|ys:2"}
        centre = {"kickoff_utc": "2026-12-10T17:45:00Z", "kickoff_source": "https://example.test/day"}
        apply_kickoff_contract.adopt_centre_time(row, centre)
        self.assertEqual("2026-12-10T17:45:00Z", row["kickoff_utc"])
        self.assertNotIn("kickoff_corrected_from", row)


class TheRepairLane(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        rows = [
            {"match_key": "2026-12-10|20:00|ys:1|ys:2", "date": "2026-12-10",
             "kickoff_utc": "2026-12-10T20:00:00Z", "canon": "|ys:1|ys:2", "added_by": "tests",
             "rejected_legacy_keys": [{"key": "2026-12-10|20:00|ys:1|ys:2", "why": "retired then landed on"}]},
            {"match_key": "2026-12-10|17:45|ys:3|ys:4", "date": "2026-12-10",
             "kickoff_utc": "2026-12-10T17:45:00Z", "canon": "|ys:3|ys:4", "added_by": "tests",
             "kickoff_policy": "restored_from_source",
             "kickoff_sources": [{"url": "https://example.test/day", "read_at_utc": "2026-12-09T05:06:09Z",
                                  "value_utc": "2026-12-10T19:45:00Z"}]},
            {"match_key": "2026-12-10|15:00|ys:5|ys:6", "date": "2026-12-10",
             "kickoff_utc": "2026-12-10T15:00:00Z", "canon": "|ys:5|ys:6", "added_by": "tests",
             "kickoff_policy": "restored_from_source"},
            {"match_key": "2026-12-13|14:00|ys:7|ys:8", "date": "2026-12-13",
             "kickoff_utc": "2026-12-13T14:00:00Z", "canon": "|ys:7|ys:8", "added_by": "tests",
             "kickoff_corrected_from": None, "kickoff_corrected_note": "the key came from the corrected time"},
        ]
        with open(os.path.join(self.tmp, "match_channels.json"), "w") as f:
            json.dump({"matches": rows}, f)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_lane(self):
        return subprocess.run([sys.executable, REPAIR, "--root", self.tmp], capture_output=True, text=True)

    def test_it_clears_the_three_records_and_says_how_many(self):
        r = self.run_lane()
        self.assertEqual(0, r.returncode, r.stdout + r.stderr)
        self.assertIn("self_key    cleared 1 row(s)", r.stdout)
        self.assertIn("recorded 2 row(s): 1 kickoff_corrected_from, 1 kickoff_conflict", r.stdout)
        self.assertIn("null_record dropped 1 row(s)", r.stdout)
        rows = {x["match_key"]: x for x in json.load(open(os.path.join(self.tmp, "match_channels.json")))["matches"]}
        self.assertNotIn("rejected_legacy_keys", rows["2026-12-10|20:00|ys:1|ys:2"])
        self.assertEqual("2026-12-10T19:45:00Z", rows["2026-12-10|17:45|ys:3|ys:4"]["kickoff_corrected_from"])
        self.assertEqual("restored_from_source_with_no_source",
                         rows["2026-12-10|15:00|ys:5|ys:6"]["kickoff_conflict"]["why"])
        self.assertNotIn("kickoff_corrected_note", rows["2026-12-13|14:00|ys:7|ys:8"])

    def test_a_second_run_writes_nothing(self):
        self.run_lane()
        r = self.run_lane()
        self.assertEqual(0, r.returncode, r.stdout + r.stderr)
        self.assertIn("nothing to repair", r.stdout)


if __name__ == "__main__":
    unittest.main()
