"""A kickoff_map row joins on evidence or says why it cannot.

Owner 2026-12-07: the map keyed by slug pair where match_channels keys by ys id pair, so zero of its keys existed
in the channels file and 75 of 137 rows had nothing to join on. The binding is by ys_match_id first, then by an
exact home/away pair the tree already carries. A name that could be two clubs is never resolved by picking one.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import bind_kickoff_map_keys as B  # noqa: E402

FEED = {"matches": [
    {"match_key": "2026-12-06|11:30|ys:10233|ys:9804", "home_name_ar": "جنوى", "away_name_ar": "تورينو",
     "home_slug": "ys:10233", "away_slug": "ys:9804", "ys_match_id": "5781827",
     "kickoff_utc": "2026-12-06T11:30:00Z"},
    {"match_key": "2026-12-07|18:00|ys:1|ys:2", "home_name_ar": "بازل", "away_name_ar": "سيرفيت",
     "home_slug": "ys:1", "away_slug": "ys:2", "kickoff_utc": "2026-12-07T18:00:00Z"},
    {"match_key": "2026-12-09|18:00|ys:3|ys:4", "home_name_ar": "بازل", "away_name_ar": "سيرفيت",
     "home_slug": "ys:3", "away_slug": "ys:4", "kickoff_utc": "2026-12-09T18:00:00Z"},
]}


def row(home, away, **kw):
    r = {"date_cairo": "2026-12-06", "kickoff_utc": "2026-12-06T11:30:00Z", "home": home, "away": away,
         "comp": "دوري", "ys_match_id": None}
    r.update(kw)
    return r


class Bind(unittest.TestCase):
    def test_a_row_with_a_ys_match_id_takes_the_channels_key(self):
        rec = B.bind_in_order([row("جنوى", "تورينو", ys_match_id="5781827")], FEED)[0]
        self.assertEqual(rec["match_key"], "2026-12-06|11:30|ys:10233|ys:9804")
        self.assertTrue(rec["key_source"].startswith("ys_match_id"))
        self.assertFalse(rec["kickoff_differs"])

    def test_a_pair_the_tree_carries_is_bound_by_its_own_key(self):
        rec = B.bind_in_order([row("جنوى", "تورينو")], FEED)[0]
        self.assertEqual(rec["match_key"], "2026-12-06|11:30|ys:10233|ys:9804")
        self.assertEqual(rec["key_source"], "club pair, exact")

    def test_an_ambiguous_pair_is_not_resolved(self):
        rec = B.bind_in_order([row("بازل", "سيرفيت")], FEED)[0]
        self.assertNotIn("match_key", rec)
        self.assertIn("2 keys", rec["unbound_reason"])
        self.assertEqual(len(rec["key_candidates"]), 2)

    def test_a_pair_the_tree_does_not_carry_is_unbound_with_its_reason(self):
        rec = B.bind_in_order([row("نيو انجلاند ريفليوشن", "كولومبوس كرو")], FEED)[0]
        self.assertNotIn("match_key", rec)
        self.assertIn("is on no row in the tree", rec["unbound_reason"])

    def test_a_row_with_a_different_time_from_its_channels_row_says_so(self):
        rec = B.bind_in_order([row("جنوى", "تورينو", ys_match_id="5781827",
                                   kickoff_utc="2026-12-06T13:30:00Z")], FEED)[0]
        self.assertTrue(rec["kickoff_differs"])

    def test_every_row_ends_up_either_bound_or_reasoned(self):
        doc = {"matches": [row("جنوى", "تورينو"), row("بازل", "سيرفيت"), row("أ", "ب")]}
        stats = B.apply(doc, FEED)
        self.assertEqual(stats["bound"] + stats["unbound"], 3)
        for r in doc["matches"]:
            self.assertTrue(r.get("match_key") or r.get("unbound_reason"), r)
        self.assertEqual(stats["by_source"]["club pair"], 1)


class OneRuleOneFunction(unittest.TestCase):
    """Owner 2026-12-08 (parent): bind() and bind_in_order() were the same rule written twice. Production called
    one of them and the other was dead - and a dead copy of a rule still reads as the rule, so the next person to
    change the binding would have had two places to change and no way to see which one runs. One calculation, one
    function, production calls it, the test exercises it.
    """

    def test_the_module_has_one_binder(self):
        self.assertTrue(hasattr(B, "bind_in_order"), "the binder production calls is gone")
        self.assertFalse(hasattr(B, "bind"),
                         "a second binder is back: production calls bind_in_order, so this one cannot be live")

    def test_apply_and_the_binder_agree_row_by_row(self):
        doc = {"matches": [row("جنوى", "تورينو"), row("بازل", "سيرفيت"), row("أ", "ب")]}
        recs = B.bind_in_order(doc["matches"], FEED)
        B.apply(doc, FEED)
        for r, rec in zip(doc["matches"], recs):
            self.assertEqual(r.get("match_key"), rec.get("match_key"))
            self.assertEqual(r.get("unbound_reason"), rec.get("unbound_reason"))


if __name__ == "__main__":
    unittest.main()
