"""A corrected kickoff moves its row; it never publishes a second one.

Owner 2026-12-07: four round-13 Egyptian fixtures sat at 15:00Z where every live source said 18:00Z. Because
match_key carries the time, a correction mints a new key, and the append-only layer would have put the right
fixture beside the wrong one. These tests pin the re-key path: the row moves, the retired key is kept and can never
come back, a refusal lands nothing, and a second run is a no-op.
"""
import copy
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import apply_match_channels_patch as A  # noqa: E402

OLD = "2026-12-27|15:00|ys:101754|ys:687954"
NEW = "2026-12-27|18:00|ys:101754|ys:687954"
NEWROW = "2026-12-24|15:00|ys:101745|ys:101766"


def feed():
    return {"matches": [
        {"match_key": OLD, "date": "2026-12-27", "kickoff_utc": "2026-12-27T15:00:00Z",
         "kickoff_gmt": "15:00", "home_slug": "ys:101754", "away_slug": "ys:687954",
         "home_name_ar": "الشرقية إنبي", "away_name_ar": "البنك الاهلي",
         "pairs": [{"channel": "beIN 1"}], "broadcasts": [{"channel": "beIN 1"}],
         "kickoff_source": None, "kickoff_state": "single_source", "legacy_keys": []},
        {"match_key": "2026-12-28|18:00|ys:1|ys:2", "date": "2026-12-28",
         "kickoff_utc": "2026-12-28T18:00:00Z", "home_slug": "ys:1", "away_slug": "ys:2",
         "home_name_ar": "أ", "away_name_ar": "ب", "pairs": [], "broadcasts": [], "legacy_keys": []},
    ]}


def correction(**kw):
    row = {"match_key": NEW, "date": "2026-12-27", "kickoff_utc": "2026-12-27T18:00:00Z",
           "kickoff_gmt": "18:00", "canon": "2026-12-27T18:00:00|ys:101754|ys:687954",
           "kickoff_source": "two live listings, read 2026-12-07", "kickoff_state": "corroborated",
           "home_slug": "ys:101754", "away_slug": "ys:687954",
           "pairs": [], "broadcasts": [], "legacy_keys": [OLD]}
    row.update(kw)
    return {"retired_key": OLD, "new_key": NEW, "row": row}


def new_row(**kw):
    row = {"match_key": NEWROW, "date": "2026-12-24", "kickoff_utc": "2026-12-24T15:00:00Z",
           "home_name_ar": "الاتحاد السكندري", "away_name_ar": "زد", "home_crest": None,
           "pairs": [], "broadcasts": [], "kickoff_source": "two live listings, read 2026-12-07"}
    row.update(kw)
    return {"row": row}


def patch(corrections=None, new=None, key_map=None):
    return {"schema": "match-channels-patch/1",
            "corrections": [correction()] if corrections is None else corrections,
            "new_row": new_row() if new is None else new,
            "key_map": key_map or {OLD: NEW}}


class Rekey(unittest.TestCase):
    def test_the_row_moves_and_never_sits_beside_its_retired_key(self):
        f = feed()
        res = A.apply_patch(f, patch())
        self.assertEqual(res["problems"], [])
        self.assertEqual(res["before"], 2)
        self.assertEqual(res["after"], 3)
        self.assertEqual(res["rekeyed"], 1)
        self.assertEqual(res["appended"], 1)
        keys = [m["match_key"] for m in f["matches"]]
        self.assertIn(NEW, keys)
        self.assertNotIn(OLD, keys)
        row = [m for m in f["matches"] if m["match_key"] == NEW][0]
        self.assertEqual(row["kickoff_utc"], "2026-12-27T18:00:00Z")
        # the retired key names the OLD time, so it is not a legacy key: it lives in rekeyed_from and the
        # rejected list with its reason (a legacy key promises the row's own kickoff)
        self.assertEqual(row["legacy_keys"], [])
        self.assertEqual(row["rekeyed_from"], OLD)
        self.assertEqual([j["key"] for j in row["rejected_legacy_keys"]], [OLD])
        self.assertTrue(row["rejected_legacy_keys"][0]["why"])

    def test_a_stated_channel_survives_the_correction(self):
        f = feed()
        A.apply_patch(f, patch())
        row = [m for m in f["matches"] if m["match_key"] == NEW][0]
        self.assertEqual(row["pairs"], [{"channel": "beIN 1"}])
        self.assertEqual(row["broadcasts"], [{"channel": "beIN 1"}])

    def test_the_retired_key_can_never_come_back(self):
        f = feed()
        A.apply_patch(f, patch())
        again = {"schema": "match-channels-patch/1", "corrections": [], "key_map": {},
                 "new_rows": [{"row": {"match_key": OLD, "date": "2026-12-27",
                                       "kickoff_utc": "2026-12-27T15:00:00Z",
                                       "home_name_ar": "الشرقية إنبي", "away_name_ar": "البنك الاهلي"}}]}
        res = A.apply_patch(f, again)
        self.assertTrue(res["problems"])
        self.assertEqual(len(f["matches"]), 3)
        self.assertEqual([m["match_key"] for m in f["matches"]].count(OLD), 0)

    def test_an_absent_retired_key_refuses_the_whole_patch(self):
        before = feed()
        bad = correction()
        bad["retired_key"] = "2026-12-27|15:00|ys:9|ys:9"
        f2 = copy.deepcopy(before)
        res = A.apply_patch(f2, patch(corrections=[bad]))
        self.assertTrue(res["problems"])
        self.assertEqual(f2, before)

    def test_the_ids_must_agree(self):
        f = feed()
        bad = correction()
        bad["new_key"] = "2026-12-27|18:00|ys:101754|ys:111111"
        bad["row"]["match_key"] = bad["new_key"]
        res = A.apply_patch(f, patch(corrections=[bad]))
        self.assertTrue(any("different clubs" in p for p in res["problems"]))

    def test_the_time_must_agree_with_the_new_key(self):
        f = feed()
        res = A.apply_patch(f, patch(corrections=[correction(kickoff_utc="2026-12-27T20:00:00Z")]))
        self.assertTrue(any("disagrees with the new key" in p for p in res["problems"]))

    def test_a_second_run_is_a_no_op(self):
        f = feed()
        A.apply_patch(f, patch())
        res = A.apply_patch(f, patch())
        self.assertEqual(res["problems"], [])
        self.assertEqual(res["rekeyed"], 0)
        self.assertEqual(res["appended"], 0)
        self.assertEqual(res["skipped"], 2)
        self.assertEqual(len(f["matches"]), 3)

    def test_several_new_rows_append(self):
        f = feed()
        p = patch()
        p["new_rows"] = [
            {"row": {"match_key": "2026-12-10|15:00|ys:139526|ys:585662", "date": "2026-12-10",
                     "kickoff_utc": "2026-12-10T15:00:00Z",
                     "home_name_ar": "بترول أسيوط", "away_name_ar": "زد"}},
            {"row": {"match_key": "2026-12-10|18:00|ys:316504|ys:205189", "date": "2026-12-10",
                     "kickoff_utc": "2026-12-10T18:00:00Z",
                     "home_name_ar": "أبو قير للأسمدة", "away_name_ar": "سموحة"}}]
        res = A.apply_patch(f, p)
        self.assertEqual(res["problems"], [])
        self.assertEqual(res["appended"], 3)
        self.assertEqual(res["after"], 5)

    def test_the_centre_moves_with_the_fixture(self):
        centre = {"matches": [{"match_key": OLD, "date": "2026-12-27",
                               "kickoff_utc": "2026-12-27T15:00:00Z",
                               "canon": "2026-12-27T15:00:00|ys:101754|ys:687954",
                               "legacy_keys": []}]}
        side = A.apply_centre(centre, patch())
        self.assertEqual(side["moved"], 1)
        self.assertEqual(len(centre["matches"]), 1)
        r = centre["matches"][0]
        self.assertEqual(r["match_key"], NEW)
        self.assertEqual(r["kickoff_utc"], "2026-12-27T18:00:00Z")
        self.assertEqual(r["canon"], "2026-12-27T18:00:00|ys:101754|ys:687954")
        self.assertEqual(r["rekeyed_from"], OLD)
        self.assertEqual([j["key"] for j in r["rejected_legacy_keys"]], [OLD])

    def test_the_stats_key_moves_and_its_key_map_repoints(self):
        stats = {"matches": [{"match_key": OLD, "kickoff_utc": "2026-12-27T15:00:00Z", "stats": {}}],
                 "key_map": {}}
        side = A.apply_stats(stats, patch())
        self.assertEqual(side["moved"], 1)
        self.assertEqual(stats["matches"][0]["match_key"], NEW)
        self.assertEqual(stats["matches"][0]["rekeyed_from"], OLD)
        self.assertEqual(stats["key_map"], {OLD: NEW})

    def test_a_centre_without_the_row_is_not_an_error(self):
        centre = {"matches": []}
        self.assertEqual(A.apply_centre(centre, patch())["absent"], 1)


if __name__ == "__main__":
    unittest.main()
