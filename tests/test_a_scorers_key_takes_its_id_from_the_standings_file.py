"""A scorers key takes its 365 id from the standings file, and an entry with no row says so.

Owner 2026-12-16 11:21 Cairo, measured on the served `competition_scorers.json` (40 keys): seven carried no
`canonical_id`. Six of them are competitions `competition_standings_dedup.json` already links to a 365 id; the seventh,
`المباريات الودية للأندية`, carries `competition_id: null` there, so it keeps no id rather than being given one.

The rule these tests pin: the id is read from the file that records which 365 competition a name is, an id is never
invented, and an entry with no row of any kind is marked `empty` so a screen does not draw an empty panel for it.
Nothing here reads the served file, so it is green on the tree that adds the rule and does not wait for a lane run.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import build_competition_tables as bct  # noqa: E402

DEDUP = os.path.join(ROOT, "competition_standings_dedup.json")

# the six the served file carried without an id and the standings file can identify, with the id it records
SIX = {
    "كأس آسيا": "6196",
    "كأس السوبر الإسباني": "15",
    "كأس العالم": "5930",
    "كأس خادم الحرمين الشريفين": "5501",
    "كأس السوبر الأفريقي": "5581",
    "كأس السوبر المصري": "5595",
}
NO_ID = "المباريات الودية للأندية"


class TheIdComesFromTheStandingsFile(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not os.path.exists(DEDUP):
            raise unittest.SkipTest("no competition_standings_dedup.json to read")

    def test_the_six_take_the_id_the_standings_file_records(self):
        for name, cid in SIX.items():
            self.assertEqual(bct.standings_cid(name), "c365:%s" % cid,
                             "%r does not take the 365 id competition_standings_dedup.json records for it" % name)

    def test_the_id_is_the_one_in_the_file_not_a_literal_in_the_test(self):
        with open(DEDUP, encoding="utf-8") as f:
            doc = json.load(f)
        for name, _ in SIX.items():
            recorded = (doc["competitions"].get(name) or {}).get("competition_id")
            self.assertIsNotNone(recorded, "the dedup file no longer records an id for %r" % name)
            self.assertEqual(bct.standings_cid(name), "c365:%s" % recorded)

    def test_a_competition_the_file_cannot_identify_gets_no_id(self):
        self.assertIsNone(bct.standings_cid(NO_ID),
                          "an id was invented for a competition competition_standings_dedup.json cannot identify")
        self.assertIsNone(bct.standings_cid("اسم لا وجود له في أي ملف"))

    def test_every_id_it_returns_is_a_365_id(self):
        for name in SIX:
            got = bct.standings_cid(name)
            self.assertTrue(got.startswith("c365:"), "%r returned %r, which is not a 365 id" % (name, got))
            self.assertTrue(got.split(":", 1)[1].isdigit(), "%r returned %r, whose id is not a number" % (name, got))


class AnEntryWithNoRowSaysSo(unittest.TestCase):
    def test_an_entry_with_rows_is_not_marked_empty(self):
        doc = {"competitions": {"كأس آسيا": {"scorers": [{"player": "أ"}, {"player": "ب"}]}}}
        out = bct.apply_list_keys(doc)
        rec = out["competitions"]["كأس آسيا"]
        self.assertFalse(rec.get("empty"), "an entry carrying two rows was marked empty")
        self.assertNotIn("empty_reason", rec)

    def test_an_entry_with_no_row_is_marked_empty_and_says_why(self):
        doc = {"competitions": {"كأس العالم": {"scorers": []}}}
        out = bct.apply_list_keys(doc)
        rec = out["competitions"]["كأس العالم"]
        self.assertIs(rec.get("empty"), True, "an entry with no row was left looking like a panel with content")
        self.assertTrue(rec.get("empty_reason"), "the empty entry carries no reason")

    def test_an_entry_is_not_removed(self):
        doc = {"competitions": {"كأس العالم": {"scorers": []}}}
        out = bct.apply_list_keys(doc)
        self.assertIn("كأس العالم", out["competitions"],
                      "an empty entry was removed from the file instead of being marked")


if __name__ == "__main__":
    unittest.main()
