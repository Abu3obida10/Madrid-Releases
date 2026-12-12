#!/usr/bin/env python3
"""A row with no match id says whether the source was asked and had none, or nobody asked at all.

The public word for this row was one token, `no_source_id`, and it covered both. On the served file at
2026-12-12T12:37:07Z that was 19 rows: 15 asked on 2026-12-10 and answered `no_team_ids` (the attempt and its time are
in `data/fotmob_id_fixes.json`), and 4 never attempted, though both clubs in each fixture carry an id in
`data/fotmob_team_ids.json`. One is a limit of the source, the other is a gap of ours.

These tests run `say_why_there_is_no_id` and then the shaping the app's file gets, so the two words are followed all
the way to the three axes a reader sees.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import build_match_stats as b  # noqa: E402
import published_state as ps  # noqa: E402


class ARowWithNoIdSaysWhichFactItIs(unittest.TestCase):
    def test_an_attempt_with_no_id_publishes_the_answer_and_when_it_was_asked(self):
        entry = {}
        state = b.say_why_there_is_no_id(entry, {}, {"status": "no_team_ids",
                                                     "attempted_at_utc": "2026-12-10T16:47:58Z"})
        self.assertEqual("no_fotmob_id", state)
        self.assertEqual("no_fotmob_id", entry["state"])
        self.assertEqual("no_team_ids", entry["id_absent"])
        self.assertEqual("2026-12-10T16:47:58Z", entry["id_attempted_at_utc"])

    def test_no_attempt_is_its_own_word(self):
        entry = {}
        state = b.say_why_there_is_no_id(entry, {}, None)
        self.assertEqual("not_attempted", state)
        self.assertEqual("not_attempted", entry["id_absent"])
        self.assertNotIn("id_attempted_at_utc", entry)

    def test_a_state_change_is_recorded_like_every_other_move(self):
        entry = {}
        b.say_why_there_is_no_id(entry, {"state": "no_fotmob_id"}, None)
        self.assertEqual("no_fotmob_id", entry["state_was"])
        self.assertIn("state_since_utc", entry)

    def test_the_two_words_reach_two_different_buckets(self):
        # the point of the split: a reader of the shaped row sees a gap of ours as not_probed and the source's
        # answer as no_source_id, never the same bucket
        asked = ps.shape_stats_row({"match_key": "k1", "state": "no_fotmob_id"})["fields"]["stats"]
        never = ps.shape_stats_row({"match_key": "k2", "state": "not_attempted"})["fields"]["stats"]
        self.assertEqual("no_source_id", asked["state"])
        self.assertEqual("no_fotmob_id", asked["reason"])
        self.assertEqual("not_probed", never["state"])
        self.assertEqual("no_probe_issued", never["reason"])


if __name__ == "__main__":
    unittest.main()
