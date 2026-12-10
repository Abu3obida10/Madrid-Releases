"""The owner's competition-id decisions of 2026-12-08, asserted as data and not as a one-off edit.

He settled one id per spelling: four spellings on his list are competitions this build already publishes under another
name (an alias, not a second key), four are competitions with no entry yet but an id he gave, and three are left
name-only on purpose. A decision that only exists in a build's output is lost at the next rebuild, so each one is
checked here - and the two ways it can go wrong are checked with it: an alias that comes back as its own entry counts
one competition twice, and a name with an id that no build asks for publishes nothing.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import build_competition_canonical as C  # noqa: E402
import build_competition_tables as B  # noqa: E402

# spelling -> the id of the competition it means. The competition-id table, 2026-12-08.
ALIASES = [
    ("الدوري المغربي", "c365:557"),
    ("الدوري التركي الممتاز", "c365:78"),
    ("الرابطة المحترفة الجزائرية الأولى", "c365:560"),
    ("دوري أبطال الخليج للأندية", "c365:8400"),
]
NEW_KEYS = {
    "الدوري البولندي الممتاز": "c365:153",
    "الدوري السوداني الممتاز": "c365:5481",
    "الدوري الكرواتي الممتاز": "c365:158",
    "دوري السوبر الدنماركي": "c365:119",
}
# The names he left alone on 2026-12-08, minus the two that were left alone for a reason that stopped being true.
# The comment that stood here said "the other two are names 365 does not carry" - measured on 2026-12-10, 365 does
# carry both: it answers id 5447 as كأس سوبر إعمار (country 124, الإمارات) and id 8268 as كأس إنتركونتيننتال
# (nameForURL fifa-intercontinental-cup, country 54). Each was matched to the fixture the feed files under his name by
# kickoff minute, and each has a second witness in this repo (ys_365_crosswalk.json for the super cup, the game list of
# the Intercontinental Cup itself for the other). So they moved out of this list with their ids, and the reason that
# put them here is kept in the sentence above rather than deleted.
# The Iraqi First Division stays: its reason was that it needs its own id, and the search of 2026-12-10 found none to
# give it - 365's Iraq catalogue holds three competitions and no first division, and none of the 20 clubs in the ten
# rows filed under that name plays in 6822's table.
LEFT_ALONE = ["الدوري العراقي الدرجة الأولى"]


class Decisions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = C.build()
        cls.by_string = {}
        for e in cls.doc["competitions"]:
            for s in [e["name_ar"]] + e["aliases"]:
                cls.by_string[s] = e

    def test_a_spelling_he_called_an_alias_is_not_a_second_competition(self):
        for spelling, cid in ALIASES:
            self.assertIn(spelling, self.by_string, spelling)
            entry = self.by_string[spelling]
            self.assertEqual(entry["id"], cid, spelling)
            self.assertNotEqual(entry["name_ar"], spelling,
                                "%s is its own entry, so one competition is counted twice" % spelling)

    def test_the_four_new_competitions_carry_his_ids(self):
        unresolved = {u["string"] for u in self.doc["unresolved"]}
        for name, cid in NEW_KEYS.items():
            self.assertIn(name, self.by_string, name)
            self.assertEqual(self.by_string[name]["id"], cid, name)
            self.assertNotIn(name, unresolved, "%s still publishes as name-only" % name)

    def test_the_three_he_left_alone_stay_name_only(self):
        for name in LEFT_ALONE:
            self.assertIn(name, self.by_string, name)
            entry = self.by_string[name]
            self.assertTrue(entry["id"].startswith("name:"), entry)
            self.assertFalse(entry.get("c365_id"), entry)

    def test_the_gulf_cup_keeps_the_short_name_his_list_uses(self):
        entry = self.by_string["دوري أبطال الخليج"]
        self.assertEqual(entry["id"], "c365:8400")
        self.assertEqual(entry["name_ar"], "دوري أبطال الخليج")
        self.assertIn("دوري أبطال الخليج للأندية", entry["aliases"])

    def test_the_iraqi_first_division_is_not_the_iraqi_premier_league(self):
        # 6822 is a different competition (20 clubs against 15), so it is never this name's id
        self.assertNotEqual(self.by_string["الدوري العراقي الدرجة الأولى"].get("c365_id"), "6822")

    def test_every_name_he_gave_an_id_is_one_the_tables_build_asks_for(self):
        linked = {row[0] for row in B.LINK}
        for name in list(NEW_KEYS) + [a[0] for a in ALIASES] + ["دوري أبطال الخليج"]:
            self.assertIn(name, linked, "%s has an id but the tables build never asks for it" % name)
            self.assertNotIn(name, B.UNREACHABLE, name)

    def test_the_id_he_gave_comes_back_as_a_table_and_not_as_a_missing_one(self):
        # the id has to be one the build can actually read: a competition with a verified id that 365 serves no table
        # for would publish as no_table, which is not what he was promised for these four
        verified = json.load(open(os.path.join(ROOT, "data", "competition_ids_verified.json"), encoding="utf-8"))
        by_name = {e["feed_name"]: e for e in verified.get("entries") or []}
        for name in NEW_KEYS:
            self.assertIn(name, by_name, "%s has an id in the canonical map but no row in the verified file" % name)
            self.assertEqual(by_name[name]["status"], "table", name)
            self.assertGreater(by_name[name].get("table_rows") or 0, 0, name)


if __name__ == "__main__":
    unittest.main()
