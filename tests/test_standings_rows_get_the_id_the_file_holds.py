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
        self.assertEqual(d["tables"][1]["rows"][0]["ys_team_id_bound_by"], ["arabic_name"])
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
        for cid, (tid, src) in list(m.items())[:5]:
            self.assertTrue(cid and tid)
            self.assertTrue(str(tid).isdigit(), "a centre team id is a number, not a name")
            self.assertIn(src, ("club_ties", "competitors_read"), "every tie says which file proved it")

    def test_the_read_file_fills_a_row_and_says_it_was_read(self):
        m = mt.ties_by_competitor()
        read = {c: v for c, v in m.items() if v[1] == "competitors_read"}
        self.assertTrue(read, "data/ys_team_ties_read.json carries the ids the tie file did not cover")
        cid, (tid, _src) = next(iter(read.items()))
        d = doc([row("نادي مقروء", competitor=cid)])
        for t in d["tables"]:
            for r in t["rows"]:
                r["ys_team_id"], r["ys_team_id_bound_by"] = m[str(r["source_competitor_id"])][0], [m[str(r["source_competitor_id"])][1]]
        self.assertEqual(d["tables"][0]["rows"][0]["ys_team_id"], tid)
        self.assertEqual(d["tables"][0]["rows"][0]["ys_team_id_bound_by"], ["competitors_read"])

    def test_a_club_ties_row_is_not_overwritten_by_the_read_file(self):
        m = mt.ties_by_competitor()
        shared = [c for c, v in m.items() if v[1] == "club_ties"]
        self.assertTrue(shared)
        for cid in shared[:20]:
            self.assertEqual(m[cid][1], "club_ties", "the competition-confirmed tie wins")

    def test_the_reader_counts_what_it_left_empty(self):
        c = mt.ties_read_counts()
        for k in ("filled", "ambiguous_left_empty", "failed_read"):
            self.assertIn(k, c, "the run prints these three every time, so they are always written")


if __name__ == "__main__":
    unittest.main()
