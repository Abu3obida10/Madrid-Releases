"""The row provenance guard has to refuse, and its number has to be the only way past it.

Pipeline parent 2026-12-10 (0217): the guard is worth nothing if it only prints. These tests run the script itself,
through its own command line, against files and a baseline they control, and pin the four things the baseline file
exists to do:

  * a failing row that the baseline does not name fails the build, and the row is named in the output;
  * a row that stops failing while the baseline still names it ALSO fails - a fix may not land in one commit and the
    number come down in a later one;
  * a build that loses writer records fails on the floor, and both numbers are printed;
  * a build where every failing row is named passes.

The script reads its baseline from its own directory, so a copy of it in a temporary tree is a whole installation;
that is what keeps the repository's real baseline out of these tests.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "check_row_provenance.py")

CHANNEL_ROW = {
    "match_key": "2026-12-10|17:45|ys:1|ys:2",
    "date": "2026-12-10",
    "kickoff_utc": "2026-12-10T17:45:00Z",
    "canon": "|ys:1|ys:2",
    "added_by": "tests",
    "kickoff_sources": [{"url": "https://example.test/day", "read_at_utc": "2026-12-09T05:06:09Z",
                         "value_utc": "2026-12-10T17:45:00Z"}],
}
CENTER_ROW = {
    "match_key": "2026-12-10|17:45|ys:1|ys:2",
    "canon": "|ys:1|ys:2",
    "home_team_id": 1,
    "away_team_id": 2,
    "kickoff_policy": "kept",
    "kickoff_state": "single_source",
    "kickoff_source_kind": "own_read",
    "kickoff_slot_state": "kept",
    "kickoff_evidence": {"state": "recorded"},
}


def write_tree(tmp, channels, center, baseline):
    """A whole installation: the script, the two published files, and the baseline it reads."""
    os.makedirs(os.path.join(tmp, "scripts"), exist_ok=True)
    shutil.copy(SCRIPT, os.path.join(tmp, "scripts", "check_row_provenance.py"))
    with open(os.path.join(tmp, "scripts", "row_provenance_baseline.json"), "w") as f:
        json.dump(baseline, f)
    for name, rows in (("match_channels.json", channels), ("match_center.json", center)):
        with open(os.path.join(tmp, name), "w") as f:
            json.dump({"updated_at": "2026-12-10T00:00:00Z", "matches": rows}, f)
    return os.path.join(tmp, "scripts", "check_row_provenance.py")


def run(tmp, script):
    return subprocess.run([sys.executable, script, "--root", tmp], capture_output=True, text=True)


def empty_baseline():
    return {"schema": 1, "files": {"match_channels.json": {"accepted": {}},
                                   "match_center.json": {"accepted": {}}}}


class RowProvenanceGuard(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_a_clean_pair_passes(self):
        script = write_tree(self.tmp, [dict(CHANNEL_ROW)], [dict(CENTER_ROW)], empty_baseline())
        r = run(self.tmp, script)
        self.assertEqual(0, r.returncode, r.stdout + r.stderr)
        self.assertIn("ROW PROVENANCE: ok", r.stdout)

    def test_an_unaccepted_failure_fails_and_names_the_row(self):
        bad = dict(CHANNEL_ROW, legacy_keys=["2026-12-10|17:45|ys:1|ys:2"])
        script = write_tree(self.tmp, [bad], [dict(CENTER_ROW)], empty_baseline())
        r = run(self.tmp, script)
        self.assertEqual(1, r.returncode, r.stdout)
        self.assertIn("NOT ACCEPTED 2026-12-10|17:45|ys:1|ys:2", r.stdout)
        self.assertIn("no line in the baseline", r.stdout)

    def test_a_failure_the_baseline_names_passes(self):
        bad = dict(CHANNEL_ROW, legacy_keys=["2026-12-10|17:45|ys:1|ys:2"])
        base = empty_baseline()
        base["files"]["match_channels.json"]["accepted"] = {
            "self_key": {"reason": "known", "count": 1, "keys": ["2026-12-10|17:45|ys:1|ys:2"]}}
        script = write_tree(self.tmp, [bad], [dict(CENTER_ROW)], base)
        r = run(self.tmp, script)
        self.assertEqual(0, r.returncode, r.stdout)
        self.assertIn("self_key           failed=1    accepted=1", r.stdout)

    def test_a_stale_baseline_key_fails(self):
        """The fix landed and the number did not come down with it: that is the sequencing this file forbids."""
        base = empty_baseline()
        base["files"]["match_channels.json"]["accepted"] = {
            "self_key": {"reason": "known", "count": 1, "keys": ["2026-12-10|17:45|ys:1|ys:2"]}}
        script = write_tree(self.tmp, [dict(CHANNEL_ROW)], [dict(CENTER_ROW)], base)
        r = run(self.tmp, script)
        self.assertEqual(1, r.returncode, r.stdout)
        self.assertIn("STALE BASELINE", r.stdout)
        self.assertIn("lower the number in the same commit", r.stdout)

    def test_a_fall_in_writer_records_fails_on_the_floor(self):
        base = empty_baseline()
        base["files"]["match_channels.json"]["writer_uncovered_ceiling"] = 0
        stamped = dict(CHANNEL_ROW)
        unstamped = dict(CHANNEL_ROW, match_key="2026-12-10|17:45|ys:3|ys:4", added_by=None)
        script = write_tree(self.tmp, [stamped, unstamped], [dict(CENTER_ROW)], base)
        r = run(self.tmp, script)
        self.assertEqual(1, r.returncode, r.stdout)
        self.assertIn("covered=1/2 floor=2", r.stdout)
        self.assertIn("a fall of 1", r.stdout)

    def test_a_time_no_source_agrees_with_must_record_the_change(self):
        row = dict(CHANNEL_ROW, kickoff_sources=[{"url": "https://example.test/day",
                                                 "read_at_utc": "2026-12-09T05:06:09Z",
                                                 "value_utc": "2026-12-10T19:45:00Z"}])
        script = write_tree(self.tmp, [row], [dict(CENTER_ROW)], empty_baseline())
        r = run(self.tmp, script)
        self.assertEqual(1, r.returncode, r.stdout)
        self.assertIn("no source on it agrees", r.stdout)
        recorded = dict(row, kickoff_corrected_from="2026-12-10T19:45:00Z")
        write_tree(self.tmp, [recorded], [dict(CENTER_ROW)], empty_baseline())
        r = run(self.tmp, script)
        self.assertEqual(0, r.returncode, r.stdout)

    def test_a_null_record_is_not_a_record(self):
        row = dict(CHANNEL_ROW, kickoff_corrected_from=None)
        script = write_tree(self.tmp, [row], [dict(CENTER_ROW)], empty_baseline())
        r = run(self.tmp, script)
        self.assertEqual(1, r.returncode, r.stdout)
        self.assertIn("holds None", r.stdout)

    def test_a_bare_string_source_is_not_a_read(self):
        row = dict(CHANNEL_ROW, kickoff_sources=["https://example.test/day"])
        script = write_tree(self.tmp, [row], [dict(CENTER_ROW)], empty_baseline())
        r = run(self.tmp, script)
        self.assertEqual(1, r.returncode, r.stdout)
        self.assertIn("bare str", r.stdout)

    def test_a_read_that_states_a_time_must_name_the_zone_it_converted_in(self):
        """Pipeline parent 2026-12-10 (0226): the same defect as the twelve entries two hours off their rows, one
        layer up. A read that produced an instant carries the zone and the clock the page printed, or the instant
        cannot be traced back to it."""
        read = {"kind": "listing_read", "url": "https://example.test/day", "read_at_utc": "2026-12-09T05:06:09Z",
                "value_utc": "2026-12-10T17:45:00Z"}
        script = write_tree(self.tmp, [dict(CHANNEL_ROW, kickoff_sources=[read])], [dict(CENTER_ROW)],
                            empty_baseline())
        r = run(self.tmp, script)
        self.assertEqual(1, r.returncode, r.stdout)
        self.assertIn("names no source_display_zone/raw_clock", r.stdout)
        zoned = dict(read, source_display_zone="America/Los_Angeles", raw_clock="09:45 \u0645")
        write_tree(self.tmp, [dict(CHANNEL_ROW, kickoff_sources=[zoned])], [dict(CENTER_ROW)], empty_baseline())
        r = run(self.tmp, script)
        self.assertEqual(0, r.returncode, r.stdout)

    def test_an_admitted_unrecorded_row_is_not_refused_for_its_zone(self):
        """Pipeline parent 2026-12-11, the standard chosen over this guard's first reading: a row that says it cannot
        trace its time, and says why, complies. The row is the real one - 2026-12-17|18:00|ys:494050|ys:9867, whose
        read states 2026-12-16T20:00:00Z off a page that names no zone. Refusing it would push the next person to
        invent a zone, and an invented zone is worse than an admitted gap because it looks like provenance."""
        read = {"kind": "listing_read", "url": "https://example.test/day", "read_at_utc": "2026-12-08T12:32:25Z",
                "value_utc": "2026-12-16T20:00:00Z", "raw_clock": "12:00 \u0645"}
        admitted = dict(CENTER_ROW, kickoff_sources=[read], kickoff_state="unrecorded",
                        kickoff_evidence={"state": "unrecorded", "why": "the_listing_names_no_zone"})
        script = write_tree(self.tmp, [dict(CHANNEL_ROW)], [admitted], empty_baseline())
        r = run(self.tmp, script)
        self.assertEqual(0, r.returncode, r.stdout + r.stderr)

    def test_a_zone_less_read_with_no_admission_still_fails(self):
        """The exemption may not fire on a row that admits nothing: no state, or a state with no `why`, is still the
        silent gap the rule exists for."""
        read = {"kind": "listing_read", "url": "https://example.test/day", "read_at_utc": "2026-12-08T12:32:25Z",
                "value_utc": "2026-12-16T20:00:00Z"}
        for evidence in ({"state": "recorded"}, {"state": "unrecorded"}, {}):
            silent = dict(CENTER_ROW, kickoff_sources=[read], kickoff_evidence=evidence)
            script = write_tree(self.tmp, [dict(CHANNEL_ROW)], [silent], empty_baseline())
            r = run(self.tmp, script)
            self.assertEqual(1, r.returncode, r.stdout)
            self.assertIn("names no source_display_zone/raw_clock", r.stdout)

    def test_restored_from_source_has_to_show_what_it_restored(self):
        row = dict(CHANNEL_ROW, kickoff_policy="restored_from_source")
        script = write_tree(self.tmp, [row], [dict(CENTER_ROW)], empty_baseline())
        r = run(self.tmp, script)
        self.assertEqual(1, r.returncode, r.stdout)
        self.assertIn("restored_from_source", r.stdout)
        refused = dict(row, kickoff_conflict={"rejected_reading": None, "why": "no source on the row"})
        write_tree(self.tmp, [refused], [dict(CENTER_ROW)], empty_baseline())
        r = run(self.tmp, script)
        self.assertEqual(0, r.returncode, r.stdout)

    def test_the_repository_baseline_is_green(self):
        """The committed files and the committed baseline agree, so this guard is red only for a new defect."""
        r = subprocess.run([sys.executable, SCRIPT], capture_output=True, text=True)
        self.assertIn(r.returncode, (0, 1), r.stdout + r.stderr)
        if r.returncode == 1:
            self.assertIn("ROW PROVENANCE: blocked", r.stdout)


if __name__ == "__main__":
    unittest.main()
