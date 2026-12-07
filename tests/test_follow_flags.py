"""Every centre row carries `followed` and the reason, decided in the club file's own order.

Owner 2026-12-07 (parent): the decision order is favourite, competition, followed_club, hide. A favourite is not a
followed club: the three he named outrank everything, and the rest of his clubs only rescue a fixture the
competition rule would have hidden. The reason code has to say which rule fired, or that distinction is lost.

The trap this pins: 'الدوري الإنجليزي' is a prefix of 'الدوري الإنجليزي | الدرجة الأولى' and they are different
competitions. Exact match only, never substring.
"""
import hashlib
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import apply_follow_flags as ff  # noqa: E402

ALIAS = os.path.join(ROOT, "data", "competition_alias_table.json")
CLUBS = os.path.join(ROOT, "data", "follow_filter_clubs.json")


def doc(*rows):
    return {"updated_at": "2026-12-07T13:00:00Z", "matches": list(rows)}


def row(key, comp, home=None, away=None, hid=None, aid=None):
    return {"match_key": key, "competition_ar": comp, "home_team_id": hid, "away_team_id": aid,
            "home_ar": home or "أ", "away_ar": away or "ب"}


class Inputs(unittest.TestCase):
    def test_the_two_inputs_are_the_pair_main_named(self):
        with open(ALIAS, "rb") as f:
            self.assertEqual(hashlib.sha256(f.read()).hexdigest()[:12], "85eb8d2b2d9a")
        with open(CLUBS, "rb") as f:
            self.assertEqual(hashlib.sha256(f.read()).hexdigest()[:12], "1490c31b199a")

    def test_a_wrong_schema_is_refused_rather_than_stamped(self):
        import tempfile
        tmp = tempfile.mkdtemp()
        bad = os.path.join(tmp, "clubs.json")
        with open(bad, "w", encoding="utf-8") as f:
            json.dump({"schema": "follow-filter-clubs/1", "favourites": [], "followed_clubs": []}, f)
        with self.assertRaises(ValueError):
            ff.apply(doc(row("k", "الدوري المصري")), ALIAS, bad)


class Decision(unittest.TestCase):
    def test_a_favourite_outranks_its_competition(self):
        d = doc(row("k", "الدوري المصري", hid=101745))
        stamp = ff.apply(d, ALIAS, CLUBS)
        self.assertEqual(d["matches"][0]["follow_reason"], ff.FAVOURITE)
        self.assertTrue(d["matches"][0]["followed"])
        self.assertEqual(stamp["reasons"][ff.FAVOURITE], 1)

    def test_a_competition_on_his_list_shows(self):
        d = doc(row("k", "الدوري الإنجليزي"))
        ff.apply(d, ALIAS, CLUBS)
        self.assertEqual(d["matches"][0]["follow_reason"], ff.COMPETITION)

    def test_a_string_that_only_contains_a_followed_name_does_not_match(self):
        # the table maps 'الدوري الإنجليزي | الدرجة الأولى' to the Championship by its own entry, which is on his
        # list. A string with no entry that merely contains a followed name is not the same competition.
        d = doc(row("k", "الدوري الإنجليزي للهواة"))
        ff.apply(d, ALIAS, CLUBS)
        self.assertEqual(d["matches"][0]["follow_reason"], ff.HIDDEN)
        self.assertFalse(d["matches"][0]["followed"])

    def test_the_table_entry_decides_a_competition_that_is_not_the_prefix(self):
        d = doc(row("k", "الدوري الإنجليزي | الدرجة الأولى"))
        ff.apply(d, ALIAS, CLUBS)
        self.assertEqual(d["matches"][0]["follow_reason"], ff.COMPETITION)
        self.assertEqual(d["matches"][0]["follow_evidence"]["maps_to"], "تشامبيون شيب")

    def test_a_followed_club_rescues_a_fixture_in_a_league_he_does_not_follow(self):
        clubs = json.load(open(CLUBS, encoding="utf-8"))["followed_clubs"]
        c = clubs[0]
        d = doc(row("k", "دوري غير متابع", hid=c["ys_id"]))
        ff.apply(d, ALIAS, CLUBS)
        self.assertEqual(d["matches"][0]["follow_reason"], ff.FOLLOWED_CLUB)
        self.assertTrue(d["matches"][0]["followed"])

    def test_a_hidden_row_stays_in_the_file(self):
        d = doc(row("k", "دوري غير متابع"))
        stamp = ff.apply(d, ALIAS, CLUBS)
        self.assertEqual(len(d["matches"]), 1)
        self.assertFalse(d["matches"][0]["followed"])
        self.assertEqual(stamp["hidden"], 1)


class Stamp(unittest.TestCase):
    def test_the_stamp_names_both_inputs_and_reconciles(self):
        d = doc(row("k", "الدوري الإنجليزي"), row("j", "دوري غير متابع"))
        stamp = ff.apply(d, ALIAS, CLUBS)
        self.assertEqual(stamp["alias_table"]["schema"], "competition-alias-table/4")
        self.assertEqual(stamp["club_file"]["schema"], "follow-filter-clubs/2")
        self.assertEqual(stamp["alias_table"]["sha256"][:12], "85eb8d2b2d9a")
        self.assertEqual(stamp["club_file"]["sha256"][:12], "1490c31b199a")
        self.assertEqual(stamp["shown"] + stamp["hidden"], stamp["rows"])
        self.assertEqual(stamp["unclassified"], 0)

    def test_every_row_gets_a_boolean_and_a_reason(self):
        d = doc(row("a", "الدوري الإنجليزي"), row("b", "دوري غير متابع"))
        ff.apply(d, ALIAS, CLUBS)
        for r in d["matches"]:
            self.assertIsInstance(r["followed"], bool)
            self.assertTrue(r["follow_reason"])
            self.assertIn("competition_ar", r["follow_evidence"])


if __name__ == "__main__":
    unittest.main()
