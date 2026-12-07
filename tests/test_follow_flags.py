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
        # The pin is provenance, not a constant: main delivered the alias table as 85eb8d2b2d9a on 2026-12-07
        # 16:02, and it became d615c48be61b at 16:07 when he told us to join الدوري البرتغالي to الدوري البرتغالي
        # الممتاز in this table rather than in the box list. Anyone who edits the table moves this number on
        # purpose, with the reason in the commit; nobody edits it to make a failing test pass.
        with open(ALIAS, "rb") as f:
            self.assertEqual(hashlib.sha256(f.read()).hexdigest()[:12], "d615c48be61b")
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
        self.assertEqual(stamp["counts"]["reasons"][ff.FAVOURITE], 1)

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
        self.assertEqual(stamp["counts"]["not_followed"], 1)


class Stamp(unittest.TestCase):
    def test_the_stamp_carries_the_fields_the_verifier_reads(self):
        # Owner 2026-12-07 (parent): the contract is schema at the stamp level, alias_table_* and clubs_* for the two
        # inputs, and counts{followed, not_followed}. The verifier tolerated the older spellings and said which it
        # used, which is how a stamp passes while carrying two names for one fact.
        d = doc(row("k", "الدوري الإنجليزي"), row("j", "دوري غير متابع"))
        stamp = ff.apply(d, ALIAS, CLUBS)
        self.assertEqual(stamp["schema"], "follow-filter/1")
        self.assertEqual(stamp["alias_table_schema"], "competition-alias-table/5")
        with open(ALIAS, "rb") as f:
            self.assertEqual(stamp["alias_table_sha256"], hashlib.sha256(f.read()).hexdigest())
        self.assertEqual(stamp["clubs_schema"], "follow-filter-clubs/2")
        with open(CLUBS, "rb") as f:
            self.assertEqual(stamp["clubs_sha256"], hashlib.sha256(f.read()).hexdigest())
        self.assertEqual(stamp["counts"]["rows"], 2)
        self.assertEqual(stamp["counts"]["followed"], 1)
        self.assertEqual(stamp["counts"]["not_followed"], 1)
        self.assertEqual(stamp["counts"]["unclassified"], 0)
        self.assertEqual(stamp["counts"]["reasons"]["competition"], 1)
        self.assertEqual(stamp["counts"]["followed"] + stamp["counts"]["not_followed"], stamp["counts"]["rows"])

    def test_the_stamp_has_one_spelling_per_fact(self):
        # Fails on the stamp that carried club_file_* beside clubs_*, shown/hidden beside followed/not_followed and
        # the counts both flat and under counts. Two names for one number is the defect, not a compatibility aid.
        d = doc(row("k", "الدوري الإنجليزي"), row("j", "دوري غير متابع"))
        stamp = ff.apply(d, ALIAS, CLUBS)
        for retired in ("club_file_schema", "club_file_sha256", "club_file", "alias_table",
                        "shown", "hidden", "rows", "unclassified", "reasons"):
            self.assertNotIn(retired, stamp, "%s is a second spelling of a fact the stamp already carries" % retired)
        self.assertEqual(set(stamp["counts"]), {"rows", "followed", "not_followed", "unclassified", "reasons"})

    def test_the_stamp_names_both_inputs_and_reconciles(self):
        d = doc(row("k", "الدوري الإنجليزي"), row("j", "دوري غير متابع"))
        stamp = ff.apply(d, ALIAS, CLUBS)
        self.assertEqual(stamp["alias_table_sha256"][:12], "d615c48be61b")
        self.assertEqual(stamp["clubs_sha256"][:12], "1490c31b199a")
        self.assertEqual(stamp["counts"]["followed"] + stamp["counts"]["not_followed"], stamp["counts"]["rows"])
        self.assertEqual(stamp["counts"]["unclassified"], 0)

    def test_every_row_gets_a_boolean_and_a_reason(self):
        d = doc(row("a", "الدوري الإنجليزي"), row("b", "دوري غير متابع"))
        ff.apply(d, ALIAS, CLUBS)
        for r in d["matches"]:
            self.assertIsInstance(r["followed"], bool)
            self.assertTrue(r["follow_reason"])
            self.assertIn("competition_ar", r["follow_evidence"])


if __name__ == "__main__":
    unittest.main()


class Aliases(unittest.TestCase):
    """Two names for one competition are joined in the alias table, and the join carries its evidence."""

    def test_the_portuguese_league_is_one_competition_under_two_names(self):
        canon = ff.canonical_map(ff.load(ALIAS))
        self.assertEqual(canon.get("الدوري البرتغالي"), "الدوري البرتغالي الممتاز")
        self.assertNotIn("الدوري البرتغالي الممتاز", canon)   # the entry that carries the evidence stays itself

    def test_a_join_does_not_put_a_league_on_his_list(self):
        # both Portuguese strings are still hidden: joining names is not following a competition
        table = ff.load(ALIAS)
        for e in table["entries"]:
            if e["centre_string"] in ("الدوري البرتغالي", "الدوري البرتغالي الممتاز"):
                self.assertIsNone(e.get("maps_to"))
                self.assertEqual(e.get("render"), "hide")

    def test_a_join_to_a_string_that_is_not_an_entry_is_refused(self):
        import tempfile
        bad = {"schema": "competition-alias-table/5",
               "entries": [{"centre_string": "أ", "same_competition_as": "ب"}]}
        tmp = tempfile.mkdtemp()
        path = os.path.join(tmp, "alias.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(bad, f, ensure_ascii=False)
        with self.assertRaises(ValueError):
            ff.canonical_map(json.load(open(path, encoding="utf-8")))

    def test_a_loop_is_refused(self):
        bad = {"schema": "competition-alias-table/5",
               "entries": [{"centre_string": "أ", "same_competition_as": "ب"},
                           {"centre_string": "ب", "same_competition_as": "أ"}]}
        with self.assertRaises(ValueError):
            ff.canonical_map(bad)
