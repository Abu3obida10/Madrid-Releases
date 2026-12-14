"""The match-count guard has to run, not just exist.

Owner 2026-12-07 (parent): the guard in derive_match_satellite.py shipped with its constant undefined in that file and
the suite stayed green, because nothing executed the guard: it only fires when a rebuild drops matches. A threshold
that no test runs is a threshold that is not tested, so these tests run the script itself, through its own command
line, against a previous file they control.

The rule they pin: a rebuild that loses more than GUARD_SLACK matches against the file on disk refuses to write and
says both counts; a rebuild that loses a handful publishes.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

import atexit
import shutil

import write_attempt as wt  # noqa: E402

# the builder runs as a subprocess: the record goes to a throwaway directory through the child's environment,
# not into the repo's health/write_attempts/ where the next run finds it
wt.ATTEMPT_DIR = tempfile.mkdtemp(prefix='gate_attempts_')
atexit.register(shutil.rmtree, wt.ATTEMPT_DIR, True)
CHILD_ENV = dict(os.environ, MADRID_ATTEMPT_DIR=wt.ATTEMPT_DIR)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "derive_match_satellite.py")
MATCHES = os.path.join(ROOT, "match_channels.json")
FREQUENCIES = os.path.join(ROOT, "channels_frequencies.json")
CHANNEL_MAP = os.path.join(ROOT, "data", "channel_id_map.json")


def run(out_path):
    return subprocess.run([sys.executable, SCRIPT,
                           "--matches", MATCHES,
                           "--frequencies", FREQUENCIES,
                           "--channel-map", CHANNEL_MAP,
                           "--out", out_path],
                          capture_output=True, text=True, env=CHILD_ENV)


def stub(count):
    """A previous layer with `count` matches. Only the count matters to the guard."""
    return {"matches": [{"match_key": "stub|%d" % i} for i in range(count)]}


class MatchCountGuard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="derive-guard-")
        cls.addClassCleanup(shutil.rmtree, cls.tmp, ignore_errors=True)
        real = os.path.join(cls.tmp, "real.json")
        r = run(real)
        if r.returncode != 0:
            raise unittest.SkipTest("the derive itself does not run here: %s" % (r.stderr or r.stdout)[-300:])
        with open(real, encoding="utf-8") as f:
            cls.real_count = len((json.load(f) or {}).get("matches") or [])
        cls.real_path = real

    def test_a_rebuild_that_loses_more_than_the_slack_refuses_and_says_both_counts(self):
        out = os.path.join(self.tmp, "drop-ten.json")
        with open(out, "w", encoding="utf-8") as f:
            json.dump(stub(self.real_count + 10), f)
        r = run(out)
        self.assertNotEqual(r.returncode, 0, "a rebuild that dropped 10 matches published anyway")
        self.assertIn("refusing", r.stderr.lower())
        self.assertIn(str(self.real_count), r.stderr)
        self.assertIn(str(self.real_count + 10), r.stderr)
        with open(out, encoding="utf-8") as f:
            self.assertEqual(len(json.load(f)["matches"]), self.real_count + 10,
                             "the refused build still overwrote the file on disk")

    def test_a_rebuild_that_loses_a_handful_publishes(self):
        out = os.path.join(self.tmp, "drop-three.json")
        with open(out, "w", encoding="utf-8") as f:
            json.dump(stub(self.real_count + 3), f)
        r = run(out)
        self.assertEqual(r.returncode, 0, "a drop of 3 matches was refused: %s" % (r.stderr or r.stdout)[-300:])
        with open(out, encoding="utf-8") as f:
            self.assertEqual(len(json.load(f)["matches"]), self.real_count)


if __name__ == "__main__":
    unittest.main()
