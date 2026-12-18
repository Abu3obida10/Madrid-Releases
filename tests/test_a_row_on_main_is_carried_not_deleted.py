"""A satellite row origin/main carries, which this build derived nothing for, is carried - not deleted.

Owner 2026-12-18 (parent 13:02 EET). Measured on match-channels-file runs 50275544914 and 50280046902: both refused
on `match_key=2026-12-18|17:30|ys:205686|ys:205687`, a Saudi-league fixture hours away and inside the 34 followed
competitions, and the row was on origin/main both times. Nothing in either log said who dropped it.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "carry_the_missing_satellite_rows.py")


class CarryTheMissingRow(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.git("init", "-q")
        self.git("config", "user.email", "t@t")
        self.git("config", "user.name", "t")
        os.makedirs(os.path.join(self.tmp, "data"))
        with open(os.path.join(self.tmp, "data", "competition_alias_table.json"), "w", encoding="utf-8") as f:
            json.dump({"followed": ["الدوري السعودي"]}, f, ensure_ascii=False)
        self.write_base([{"match_key": "a|1", "competition": "الدوري السعودي"},
                         {"match_key": "c|3", "competition": "دوري مش متابع"}])
        self.git("add", "-A")
        self.git("commit", "-qm", "base")
        self.git("branch", "-M", "main")
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")

    def git(self, *args):
        return subprocess.run(["git"] + list(args), cwd=self.tmp, check=True, capture_output=True, text=True).stdout

    def write_base(self, rows):
        with open(os.path.join(self.tmp, "match_satellite_verified.json"), "w", encoding="utf-8") as f:
            json.dump({"matches": rows}, f, ensure_ascii=False)

    def run_carry(self, rows, extra=None):
        doc = {"matches": rows}
        if extra:
            doc.update(extra)
        with open(os.path.join(self.tmp, "match_satellite_verified.json"), "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False)
        out = subprocess.run([sys.executable, SCRIPT, "--file", "match_satellite_verified.json"],
                             cwd=self.tmp, capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr)
        with open(os.path.join(self.tmp, "match_satellite_verified.json"), encoding="utf-8") as f:
            return json.load(f), out.stdout

    def test_a_followed_row_is_carried_with_its_reason(self):
        doc, out = self.run_carry([])
        keys = {m["match_key"]: m for m in doc["matches"]}
        self.assertIn("a|1", keys, "a followed row origin/main carries must be carried")
        self.assertTrue(keys["a|1"].get("carried_not_derived"))
        self.assertIn("carried 1 row(s)", out)

    def test_a_row_outside_the_followed_list_is_not_carried(self):
        doc, _ = self.run_carry([])
        self.assertNotIn("c|3", {m["match_key"] for m in doc["matches"]})

    def test_a_row_the_build_keeps_out_on_purpose_is_not_carried(self):
        doc, _ = self.run_carry([], extra={"out_of_scope": {"matches": [{"match_key": "a|1"}]}})
        self.assertNotIn("a|1", {m["match_key"] for m in doc["matches"]})

    def test_a_row_this_build_already_has_is_left_alone(self):
        doc, out = self.run_carry([{"match_key": "a|1", "competition": "الدوري السعودي"}])
        self.assertNotIn("carried_not_derived", doc["matches"][0])
        self.assertIn("nothing to carry", out)


if __name__ == "__main__":
    unittest.main()
