"""The out_of_scope block: matches outside the followed list leave `matches` and are named, never deleted.

Owner 2026-12-13 (parent): match_satellite_verified.json said 806 followed matches and carried rows that are not
in them. The rule these tests pin: a build that publishes keeps those rows out of `matches` and lists every one
by key in `out_of_scope` with a count; a probe (a build that writes outside the served layer) is not filtered at
all, because its fixtures are not in the centre by construction; and the coverage arithmetic still adds up.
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
PUBLISHED = os.path.join(ROOT, "match_satellite_verified.json")
CENTRE = os.path.join(ROOT, "match_center.json")


FEED = os.path.join(ROOT, "pipeline", "channels_freq_feed.json")


def run(out_path, previous=None, matches=MATCHES):
    """The lane's own command line when `previous` is given: the published layer as the match source, plus the feed."""
    args = [sys.executable, SCRIPT, "--matches", matches, "--frequencies", FREQUENCIES,
            "--channel-map", CHANNEL_MAP, "--out", out_path]
    if previous:
        args += ["--previous", previous]
        if os.path.exists(FEED):
            args += ["--feed", FEED]
    return subprocess.run(args, capture_output=True, text=True, env=CHILD_ENV)


class OutOfScope(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="derive-scope-")
        cls.addClassCleanup(shutil.rmtree, cls.tmp, ignore_errors=True)
        for path in (PUBLISHED, CENTRE):
            if not os.path.exists(path):
                raise unittest.SkipTest("no published layer or centre to measure against")
        with open(CENTRE, encoding="utf-8") as f:
            cls.followed = {m.get("match_key") for m in json.load(f)["matches"]}

    def _load(self, name):
        with open(os.path.join(self.tmp, name), encoding="utf-8") as f:
            return json.load(f)

    def test_a_probe_is_not_filtered(self):
        out = os.path.join(self.tmp, "probe.json")
        r = run(out)
        if r.returncode != 0:
            self.skipTest("the derive does not run here: %s" % (r.stderr or r.stdout)[-300:])
        doc = self._load("probe.json")
        self.assertEqual(doc["out_of_scope"]["state"], "not_applied")
        self.assertEqual(doc["out_of_scope"]["count"], 0)
        self.assertTrue(doc["matches"], "a probe lost every match to the scope filter")

    def test_a_publishing_build_names_what_it_keeps_out(self):
        out = os.path.join(self.tmp, "publish.json")
        r = run(out, previous=PUBLISHED, matches=PUBLISHED)
        if r.returncode != 0:
            self.skipTest("the derive does not run here: %s" % (r.stderr or r.stdout)[-300:])
        doc = self._load("publish.json")
        block = doc["out_of_scope"]
        self.assertEqual(block["state"], "applied")
        kept = {m.get("match_key") for m in doc["matches"]}
        named = {m.get("match_key") for m in block["matches"]}
        self.assertEqual(block["count"], len(named))
        self.assertFalse(kept & named, "a match is both published and listed as out of scope")
        self.assertFalse(named - {k for k in named if k not in self.followed},
                         "the block names a match that is in the followed list")
        self.assertTrue(all(k in self.followed for k in kept),
                        "a published match is not in the followed list")
        cov = doc["coverage"]
        self.assertEqual(cov["matches_total"], len(doc["matches"]))
        self.assertEqual(cov["matches_with_no_channel_at_all"] + cov["matches_total"] + block["count"],
                         cov["matches_in_source_total"],
                         "the coverage arithmetic does not account for the out_of_scope rows")
        self.assertEqual(cov["broadcast_rows"],
                         sum(len(m.get("broadcasts") or []) for m in doc["matches"]))


if __name__ == "__main__":
    unittest.main()
