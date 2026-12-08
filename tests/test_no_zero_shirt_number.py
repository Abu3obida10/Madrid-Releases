"""A shirt number is never 0: 365 writes 0 for "not known", and 0 is not a number a shirt has.

Owner 2026-12-09 00:54 Cairo (parent): the published expected_lineups.json carried 117 rows with
shirt_number 0 on 2026-12-09, 107 of them bench players, and grew from 65. A zero there is a sentinel that reads
like a fact, so every count taken over the file is wrong. The mapping drops it to null, and this test pins that.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import build_expected_lineups as builder  # noqa: E402
import lineup_order  # noqa: E402


def member(pid=1, pos=1):
    return {"id": pid, "position": {"id": pos}, "yardFormation": {"line": 1, "fieldPosition": 1}}


def zero_shirt_rows(doc):
    """Every (match_key, side, group, name) whose shirt_number is 0. Empty is the only acceptable answer."""
    out = []
    for fx in (doc or {}).get("fixtures") or []:
        for side in ("home", "away"):
            s = fx.get(side) or {}
            for grp in ("starters", "bench"):
                for p in s.get(grp) or []:
                    if isinstance(p, dict) and p.get("shirt_number") == 0:
                        out.append((fx.get("match_key"), side, grp, p.get("name_ar")))
    return out


class ShirtNumber(unittest.TestCase):
    def test_a_zero_from_the_source_becomes_null(self):
        p = builder.player(member(), {1: {"name": "لاعب", "jerseyNumber": 0}})
        self.assertIsNone(p["shirt_number"])

    def test_a_real_number_is_kept(self):
        p = builder.player(member(), {1: {"name": "لاعب", "jerseyNumber": 9}})
        self.assertEqual(p["shirt_number"], 9)

    def test_a_missing_number_is_null(self):
        p = builder.player(member(), {1: {"name": "لاعب"}})
        self.assertIsNone(p["shirt_number"])

    def test_the_photo_fallback_never_names_a_zero(self):
        side = {"starters": [{"shirt_number": 0, "photo": None}, {"shirt_number": 7, "photo": None}]}
        lineup_order.mark_photos(side)
        self.assertEqual(side["starters"][0]["photo_fallback"], "initials")
        self.assertEqual(side["starters"][1]["photo_fallback"], "shirt_number")

    def test_no_zero_in_a_document_built_from_zeros(self):
        doc = {"fixtures": [{"match_key": "k", "home": {"starters": [builder.player(member(1), {1: {"jerseyNumber": 0}})],
                                                       "bench": [builder.player(member(2), {2: {"jerseyNumber": 0}})]}}]}
        self.assertEqual(zero_shirt_rows(doc), [])


if __name__ == "__main__":
    unittest.main()
