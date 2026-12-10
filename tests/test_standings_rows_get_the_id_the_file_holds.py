#!/usr/bin/env python3
"""A standings row gets the team id the file already holds, and only when the file actually says which one.

250 of 554 published rows carried no ys_team_id on 2026-12-10, so they joined a match by name, and a name is not
an identity. Two fills need no read of their own: the 365scores competitor id the row already carries, tied to a
centre team id in data/club_ties_365.json, and a unique Arabic name elsewhere in the same file. This measures the
second one's rule - a name that matches two ids is left alone - and the count of rows that still need a read.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import build_match_table as mt  # noqa: E402


def row(name, team_id=None, competitor="1"):
    r = {"name_ar": name, "source_competitor_id": competitor}
    if team_id:
        r["ys_team_id"] = team_id
    return r


def doc(*tables):
    return {"tables": [{"rows": list(t)} for t in tables]}


class TheFileFillsWhatItAlreadyKnows(unittest.TestCase):

    def test_a_name_that_matches_one_id_elsewhere_fills_the_row(self):
        d = doc([row("الهلال", "9770")], [row("الهلال")])
        named, untied = mt.fill_ties_from_the_file(d)
        self.assertEqual(named, 1)
        self.assertEqual(d["tables"][1]["rows"][0]["ys_team_id"], "9770")
        self.assertEqual(d["tables"][1]["rows"][0]["ys_team_id_source"], "same_file_unique_name")
        self.assertEqual(untied, 0, "the row is tied now, so it is not in the population that needs a read")

    def test_a_name_that_matches_two_ids_is_left_alone(self):
        # two clubs can share a name across competitions; picking one is a coin toss with an identity
        d = doc([row("الأهلي", "9770"), row("الأهلي", "9811")], [row("الأهلي")])
        named, untied = mt.fill_ties_from_the_file(d)
        self.assertEqual(named, 0)
        self.assertIsNone(d["tables"][1]["rows"][0].get("ys_team_id"))
        self.assertEqual(untied, 1, "and it stays counted as a row that needs a read")

    def test_a_row_with_no_competitor_id_is_not_counted_as_needing_a_read(self):
        d = doc([row("نادي مجهول", competitor=None)])
        _named, untied = mt.fill_ties_from_the_file(d)
        self.assertEqual(untied, 0)

    def test_a_row_that_already_has_an_id_is_never_rewritten(self):
        d = doc([row("الهلال", "9770")], [row("الهلال", "1234")])
        named, _untied = mt.fill_ties_from_the_file(d)
        self.assertEqual(named, 0)
        self.assertEqual(d["tables"][1]["rows"][0]["ys_team_id"], "1234")

    def test_the_365_ties_are_read_as_competitor_id_to_centre_id(self):
        m = mt.ties_by_competitor()
        self.assertTrue(m, "data/club_ties_365.json carries the ties this fill depends on")
        for cid, tid in list(m.items())[:5]:
            self.assertTrue(cid and tid)
            self.assertTrue(str(tid).isdigit(), "a centre team id is a number, not a name")


if __name__ == "__main__":
    unittest.main()
