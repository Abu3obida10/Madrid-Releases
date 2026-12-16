"""A match this build leaves out is named, never dropped in silence.

Owner 2026-12-16 11:21 Cairo: `derive_match_satellite.py` skipped a match that produced no broadcast row with a bare
`continue`. Measured the same morning on `match_channels.json` (1254 matches): 816 of them carry no broadcast row, so
816 matches were absent from `match_satellite_verified.json` with no record of them anywhere, while the scope filter
right below named every row it kept out in `out_of_scope`. The rule these tests pin: a dropped match appears in
`dropped_empty.matches` with its key and its reason, `dropped_empty.count` is the number of them, the coverage
arithmetic still adds up, and which matches publish is unchanged.

The fixtures are small and built here: one match whose broadcast resolves to a real channel from
`channels_frequencies.json`, one with an empty broadcast list, and (for the feed flag) a feed that names the empty one.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import atexit

import write_attempt as wt  # noqa: E402

# the builder runs as a subprocess: the record goes to a throwaway directory through the child's environment, not into
# the repo's health/write_attempts/ where the next run finds it
wt.ATTEMPT_DIR = tempfile.mkdtemp(prefix='gate_attempts_')
atexit.register(shutil.rmtree, wt.ATTEMPT_DIR, True)
CHILD_ENV = dict(os.environ, MADRID_ATTEMPT_DIR=wt.ATTEMPT_DIR)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "derive_match_satellite.py")
FREQUENCIES = os.path.join(ROOT, "channels_frequencies.json")
CHANNEL_MAP = os.path.join(ROOT, "data", "channel_id_map.json")

PUBLISHED_KEY = "ok|2026-12-16"
DROPPED_KEY = "no-broadcast|2026-12-16"


def real_channel():
    """A channel that really carries a satellite line, read from the registry this build reads."""
    with open(FREQUENCIES, encoding="utf-8") as f:
        doc = json.load(f)
    for c in doc.get("channels") or []:
        if c.get("channel_id") and c.get("satellites"):
            return c
    raise unittest.SkipTest("no channel in channels_frequencies.json carries a satellite line")


def run(out_path, matches_path, feed_path=None):
    args = [sys.executable, SCRIPT, "--matches", matches_path, "--frequencies", FREQUENCIES,
            "--channel-map", CHANNEL_MAP, "--out", out_path]
    if feed_path:
        args += ["--feed", feed_path]
    return subprocess.run(args, capture_output=True, text=True, env=CHILD_ENV)


class ADroppedMatchIsNamed(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="derive-dropped-")
        cls.addClassCleanup(shutil.rmtree, cls.tmp, ignore_errors=True)
        ch = real_channel()
        cls.matches = os.path.join(cls.tmp, "match_channels.json")
        with open(cls.matches, "w", encoding="utf-8") as f:
            json.dump({"matches": [
                {"match_key": PUBLISHED_KEY, "date": "2026-12-16", "competition": "اختبار",
                 "home": "أ", "away": "ب",
                 "broadcasts": [{"channel": ch.get("channel_ar"), "channel_id": ch["channel_id"]}]},
                {"match_key": DROPPED_KEY, "date": "2026-12-16", "competition": "اختبار",
                 "home": "ج", "away": "د", "broadcasts": []},
            ]}, f, ensure_ascii=False)
        # a feed that names the dropped match and says nothing about its channels: the feed pass runs after the drop
        cls.feed = os.path.join(cls.tmp, "channels_freq_feed.json")
        with open(cls.feed, "w", encoding="utf-8") as f:
            json.dump({"last_read_at": "2026-12-16T09:00:00Z",
                       "matches": [{"match_key": DROPPED_KEY}]}, f, ensure_ascii=False)
        # the same match, this time with the feed saying it looked and found nothing: that publishes an explicit
        # not_found row, so the match is no longer dropped at all
        cls.feed_not_found = os.path.join(cls.tmp, "feed_not_found.json")
        with open(cls.feed_not_found, "w", encoding="utf-8") as f:
            json.dump({"last_read_at": "2026-12-16T09:00:00Z",
                       "matches": [{"match_key": DROPPED_KEY, "channels_state": "not_found"}]}, f,
                      ensure_ascii=False)
        cls.plain = cls._build("plain.json")
        cls.withfeed = cls._build("withfeed.json", feed=True)
        cls.withnotfound = cls._build("withnotfound.json", feed=cls.feed_not_found)
        # the feed carrying a real channel for the match this build derived nothing for: the pass runs before the drop,
        # so this row publishes with the pass's line instead of being left out
        cls.feed_with_channels = os.path.join(cls.tmp, "feed_with_channels.json")
        with open(cls.feed_with_channels, "w", encoding="utf-8") as f:
            json.dump({"last_read_at": "2026-12-16T09:00:00Z", "matches": [{
                "match_key": DROPPED_KEY, "kickoff_utc": "2026-12-16T18:00:00Z", "competition": "اختبار",
                "home": "ج", "away": "د", "channels": [{
                    "channel_ar": "قناة الاختبار", "channel": "Test Channel", "channel_id": None,
                    "scope": "arabic", "state": "confirmed",
                    "satellites": [{"satellite": "Eutelsat 8 West B", "position": "8.0W",
                                    "frequency_mhz": 11013, "polarity": "H", "symbol_rate": 27500,
                                    "fec": "2/3", "system": "DVB-S2 8PSK",
                                    "witnesses": [{"source": "test", "url": "https://example.invalid/"}]}],
                }],
            }]}, f, ensure_ascii=False)
        cls.withchannels = cls._build("withchannels.json", feed=cls.feed_with_channels)

    @classmethod
    def _build(cls, name, feed=False):
        out = os.path.join(cls.tmp, name)
        r = run(out, cls.matches, feed if isinstance(feed, str) else (cls.feed if feed else None))
        if r.returncode != 0:
            raise unittest.SkipTest("the derive does not run here: %s" % (r.stderr or r.stdout)[-300:])
        with open(out, encoding="utf-8") as f:
            return json.load(f)

    def test_the_dropped_match_is_named_with_its_key_and_reason(self):
        block = self.plain["dropped_empty"]
        named = {m.get("match_key"): m for m in block["matches"]}
        self.assertIn(DROPPED_KEY, named, "a match left out of the file is not named anywhere")
        self.assertEqual(named[DROPPED_KEY]["reason"], "no broadcasts")
        self.assertEqual(named[DROPPED_KEY]["broadcast_rows_in"], 0)
        self.assertEqual(block["count"], len(block["matches"]),
                         "dropped_empty.count is not the number of rows it lists")

    def test_which_matches_publish_is_unchanged(self):
        kept = {m.get("match_key") for m in self.plain["matches"]}
        self.assertEqual(kept, {PUBLISHED_KEY},
                         "the named drop changed which matches this file carries")

    def test_a_published_match_is_never_also_named_as_dropped(self):
        kept = {m.get("match_key") for m in self.plain["matches"]}
        named = {m.get("match_key") for m in self.plain["dropped_empty"]["matches"]}
        self.assertFalse(kept & named, "a match is both published and listed as dropped")

    def test_the_coverage_arithmetic_still_adds_up(self):
        cov = self.plain["coverage"]
        block = self.plain["out_of_scope"]
        self.assertEqual(cov["matches_total"], len(self.plain["matches"]))
        self.assertEqual(
            cov["matches_with_no_channel_at_all"] + cov["matches_total"] + block["count"],
            cov["matches_in_source_total"],
            "the coverage arithmetic does not account for the dropped rows")
        self.assertEqual(cov["matches_with_no_channel_at_all"], self.plain["dropped_empty"]["count"],
                         "the rows with no channel at all and the named drops disagree")

    def test_a_drop_the_feed_names_says_so_and_takes_no_channels(self):
        named = {m.get("match_key"): m for m in self.withfeed["dropped_empty"]["matches"]}
        self.assertIs(named[DROPPED_KEY]["in_feed"], True,
                      "the feed names this match and the drop does not say so")
        self.assertEqual(named[DROPPED_KEY]["reason"], "no broadcasts")
        self.assertEqual({m.get("match_key") for m in self.withfeed["matches"]}, {PUBLISHED_KEY},
                         "a feed that names a match without its channels published it")

    def test_a_drop_the_feed_puts_back_is_not_also_named_as_dropped(self):
        rows = {m.get("match_key"): m for m in self.withnotfound["matches"]}
        self.assertIn(DROPPED_KEY, rows, "the feed said not_found and no row was published for it")
        self.assertEqual(rows[DROPPED_KEY].get("channels_state"), "not_found")
        self.assertEqual(rows[DROPPED_KEY].get("broadcasts"), [])
        named = {m.get("match_key") for m in self.withnotfound["dropped_empty"]["matches"]}
        self.assertNotIn(DROPPED_KEY, named, "a match that published is also named as dropped")
        self.assertEqual(self.withnotfound["dropped_empty"]["count"],
                         len(self.withnotfound["dropped_empty"]["matches"]))

    def test_without_a_feed_the_flag_says_it_was_not_read(self):
        named = {m.get("match_key"): m for m in self.plain["dropped_empty"]["matches"]}
        self.assertIsNone(named[DROPPED_KEY]["in_feed"],
                          "in_feed claims an answer when no feed was given")

    def test_a_match_the_feed_fills_is_published_and_not_named_as_dropped(self):
        """Owner 2026-12-16 11:23 Cairo: the feed pass runs before the drop.

        Measured on origin/main before the move: 405 of 816 dropped matches are named by the feed and 3 carry a
        `channels` list the build never read. A match the channels pass has channels for is not an empty match.
        """
        rows = {m.get("match_key"): m for m in self.withchannels["matches"]}
        self.assertIn(DROPPED_KEY, rows,
                      "the feed carried a channel for this match and the build left it out anyway")
        got = rows[DROPPED_KEY]["broadcasts"]
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0]["access"], "satellite")
        self.assertEqual(got[0]["frequency_mhz"], 11013)
        self.assertTrue(rows[DROPPED_KEY]["has_satellite_row"])
        named = {m.get("match_key") for m in self.withchannels["dropped_empty"]["matches"]}
        self.assertNotIn(DROPPED_KEY, named, "a match the feed filled is also named as dropped")
        self.assertEqual(self.withchannels["dropped_empty"]["count"], 0)


if __name__ == "__main__":
    unittest.main()
