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
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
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
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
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


class TheShapesOfOneField(unittest.TestCase):
    """Pipeline parent 2026-12-10 (0226): kickoff_sources held three shapes and every reader in scripts/ walks it
    expecting one. The map keeps its own name, the names go to kickoff_source_names, and a read with no zone records
    the doubt instead of publishing a belief."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        rows = [
            # the shape scripts/fill_channels_from_centre.py wrote: source name -> the time that source stated
            {"match_key": "2026-12-10|17:45|ys:1|ys:2", "date": "2026-12-10",
             "kickoff_utc": "2026-12-10T17:45:00Z", "canon": "|ys:1|ys:2", "added_by": "tests",
             "kickoff_sources": {"filgoal": "2026-12-10T17:45:00Z", "ysscores": "2026-12-10T18:00:00Z"}},
            # the shape the old pipeline lane wrote: a list of names
            {"match_key": "2026-12-10|19:45|ys:3|ys:4", "date": "2026-12-10",
             "kickoff_utc": "2026-12-10T19:45:00Z", "canon": "|ys:3|ys:4", "added_by": "tests",
             "kickoff_sources": ["filgoal", "arbkoora"]},
            # a conflict recorded as a bare moment: a value, not a record
            {"match_key": "2026-12-10|20:00|ys:5|ys:6", "date": "2026-12-10",
             "kickoff_utc": "2026-12-10T20:00:00Z", "canon": "|ys:5|ys:6", "added_by": "tests",
             "kickoff_conflict": "2026-12-10T22:00:00Z"},
            # the only read states another time and names no zone
            {"match_key": "2026-12-10|21:00|ys:7|ys:8", "date": "2026-12-10",
             "kickoff_utc": "2026-12-10T21:00:00Z", "canon": "|ys:7|ys:8", "added_by": "tests",
             "kickoff_sources": [{"kind": "listing_read", "url": "https://example.test/day",
                                  "read_at_utc": "2026-12-09T05:06:09Z",
                                  "value_utc": "2026-12-10T23:00:00Z"}]},
        ]
        with open(os.path.join(self.tmp, "match_channels.json"), "w") as f:
            json.dump({"matches": rows}, f)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_lane(self):
        return subprocess.run([sys.executable, REPAIR, "--root", self.tmp], capture_output=True, text=True)

    def rows(self):
        return {x["match_key"]: x for x in json.load(open(os.path.join(self.tmp, "match_channels.json")))["matches"]}

    def test_a_map_of_who_said_what_is_not_a_list_of_reads(self):
        r = self.run_lane()
        self.assertEqual(0, r.returncode, r.stdout + r.stderr)
        row = self.rows()["2026-12-10|17:45|ys:1|ys:2"]
        self.assertNotIn("kickoff_sources", row)
        self.assertEqual({"filgoal": "2026-12-10T17:45:00Z", "ysscores": "2026-12-10T18:00:00Z"},
                         row["kickoff_source_times"])

    def test_a_list_of_names_goes_to_the_names_field(self):
        self.run_lane()
        row = self.rows()["2026-12-10|19:45|ys:3|ys:4"]
        self.assertNotIn("kickoff_sources", row)
        self.assertEqual(["filgoal", "arbkoora"], row["kickoff_source_names"])

    def test_a_bare_moment_becomes_the_record_it_should_have_been(self):
        self.run_lane()
        row = self.rows()["2026-12-10|20:00|ys:5|ys:6"]
        self.assertEqual("recorded_as_a_bare_value", row["kickoff_conflict"]["why"])
        self.assertEqual({"value_utc": "2026-12-10T22:00:00Z"}, row["kickoff_conflict"]["rejected_reading"])
        self.assertEqual("2026-12-10T20:00:00Z", row["kickoff_conflict"]["kept_time_utc"])

    def test_a_read_with_no_zone_records_the_doubt_and_moves_nothing(self):
        self.run_lane()
        row = self.rows()["2026-12-10|21:00|ys:7|ys:8"]
        self.assertEqual("2026-12-10T21:00:00Z", row["kickoff_utc"], "the published time does not move")
        self.assertNotIn("kickoff_corrected_from", row, "nothing here claims the row was corrected")
        self.assertEqual("the_read_states_a_time_and_names_no_zone", row["kickoff_conflict"]["why"])
        self.assertEqual("2026-12-10T21:00:00Z", row["kickoff_conflict"]["kept_time_utc"])

    def test_the_second_run_finds_nothing_left(self):
        self.run_lane()
        r = self.run_lane()
        self.assertEqual(0, r.returncode, r.stdout + r.stderr)
        self.assertIn("nothing to repair", r.stdout)


class TheBaselineIsMeasuredWhereItLands(unittest.TestCase):
    """Pipeline parent 2026-12-10 (0226): the published file is rebuilt every cycle, so a baseline carried in a patch
    describes the file it was measured on and nothing else. The landing run measures its own tree instead."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        os.makedirs(os.path.join(self.tmp, "scripts"))
        shutil.copy(os.path.join(ROOT, "scripts", "check_row_provenance.py"),
                    os.path.join(self.tmp, "scripts", "check_row_provenance.py"))
        row = {"match_key": "2026-12-10|21:00|ys:7|ys:8", "date": "2026-12-10",
               "kickoff_utc": "2026-12-10T21:00:00Z", "canon": "|ys:7|ys:8", "added_by": "tests",
               "kickoff_sources": [{"kind": "listing_read", "url": "https://example.test/day",
                                    "read_at_utc": "2026-12-09T05:06:09Z",
                                    "value_utc": "2026-12-10T23:00:00Z"}]}
        with open(os.path.join(self.tmp, "match_channels.json"), "w") as f:
            json.dump({"matches": [row]}, f)
        with open(os.path.join(self.tmp, "match_center.json"), "w") as f:
            json.dump({"matches": [{"match_key": "2026-12-10|21:00|ys:7|ys:8", "canon": "|ys:7|ys:8",
                                    "home_team_id": 7, "away_team_id": 8, "kickoff_policy": "kept",
                                    "kickoff_state": "single_source", "kickoff_source_kind": "own_read",
                                    "kickoff_slot_state": "kept", "kickoff_evidence": {"state": "recorded"}}]}, f)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_the_landing_run_writes_the_baseline_for_the_tree_it_repaired(self):
        r = subprocess.run([sys.executable, REPAIR, "--root", self.tmp, "--write-baseline"],
                           capture_output=True, text=True)
        self.assertEqual(0, r.returncode, r.stdout + r.stderr)
        base = json.load(open(os.path.join(self.tmp, "scripts", "row_provenance_baseline.json")))
        named = base["files"]["match_channels.json"]["accepted"]["read_zone"]
        self.assertEqual(["2026-12-10|21:00|ys:7|ys:8"], named["keys"])
        self.assertIn("cannot be traced back to the clock", named["reason"])
        guard = subprocess.run([sys.executable, os.path.join(self.tmp, "scripts", "check_row_provenance.py"),
                                "--root", self.tmp], capture_output=True, text=True)
        self.assertEqual(0, guard.returncode, guard.stdout)
        self.assertIn("ROW PROVENANCE: ok", guard.stdout)


if __name__ == "__main__":
    unittest.main()


class ABaselineMayNotAcceptWhatThisBuildBroke(unittest.TestCase):
    """A baseline may excuse a row that was already failing; it may not excuse a row this build just broke.

    On 2026-12-12 commit 8174b733 moved seven kickoffs nine hours and then widened
    scripts/row_provenance_baseline.json to accept exactly those seven keys - match_center.identity 1 to 8, the new
    keys being the rows the same commit had just broken - so the guard was handed the row it was failing on and
    passed. The refusal below is what turns that into a red run instead of a green one.
    """

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        os.makedirs(os.path.join(self.tmp, "scripts"))
        shutil.copy(os.path.join(ROOT, "scripts", "check_row_provenance.py"),
                    os.path.join(self.tmp, "scripts", "check_row_provenance.py"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write_tree(self, kickoff, extra=None):
        rows = [{"match_key": "2026-12-14|18:00|ys:101745|ys:139526", "date": "2026-12-14",
                 "kickoff_utc": kickoff, "canon": "|ys:101745|ys:139526", "added_by": "tests",
                 "kickoff_sources": [{"kind": "listing_read", "url": "https://example.test/day",
                                      "read_at_utc": "2026-12-10T22:14:55Z",
                                      "value_utc": kickoff}]}]
        if extra:
            rows.append({"match_key": extra, "date": extra[:10], "kickoff_utc": extra[11:16].replace('|', ':') + ':00Z',
                         "canon": extra[11:], "added_by": "tests",
                         "kickoff_sources": [{"kind": "listing_read", "url": "https://example.test/day",
                                              "read_at_utc": "2026-12-10T22:14:55Z",
                                              "value_utc": "2026-12-14T20:00:00Z"}]})
        with open(os.path.join(self.tmp, "match_channels.json"), "w") as f:
            json.dump({"matches": rows}, f)
        with open(os.path.join(self.tmp, "match_center.json"), "w") as f:
            json.dump({"matches": []}, f)

    def test_a_new_failing_key_refuses_the_baseline(self):
        self.write_tree("2026-12-14T18:00:00Z")
        first = subprocess.run([sys.executable, REPAIR, "--root", self.tmp, "--write-baseline"],
                               capture_output=True, text=True)
        self.assertEqual(0, first.returncode, first.stdout + first.stderr)
        base_path = os.path.join(self.tmp, "scripts", "row_provenance_baseline.json")
        before = json.load(open(base_path))
        # the build breaks a row it had not broken before, then asks for a baseline that covers it
        self.write_tree("2026-12-14T18:00:00Z", extra="2026-12-14|20:00|ys:8667|ys:8586")
        second = subprocess.run([sys.executable, REPAIR, "--root", self.tmp, "--write-baseline"],
                                capture_output=True, text=True)
        self.assertNotEqual(0, second.returncode, 'a key this build broke must not be accepted')
        self.assertIn("BASELINE REFUSED", second.stdout)
        self.assertEqual(before, json.load(open(base_path)), 'the baseline must be left as it was')
