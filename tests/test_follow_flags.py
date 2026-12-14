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
import shutil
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
        # الممتاز in this table rather than in the box list. It became 629a8c8ab884 on 2026-12-08 when the fold and the
        # round-suffix rule went in and every string the built centre carries was recorded in fold_resolutions.
        # It became 9be50fa3bb49 the same day when the owner rejected «تشامبيونز شيب» as a published name: both centre
        # strings and the followed entry now resolve to دوري الدرجة الأولى الإنجليزي, and rule 5 says so.
        # Anyone who edits the table moves this number on purpose, with the reason in the commit; nobody edits it
        # to make a failing test pass. It became 9be50fa3bb49 on 2026-12-10 when the scope table gained
        # كأس السوبر السعودي and كأس السوبر الإيطالي as show. It became f4f87b3c6cf0 the same day when كأس عاصمة
        # مصر got its row (it was in .followed and had none, so it resolved by fold) and the nine names on his
        # list got theirs, eight of them with rows: 0 so the table reads as complete rather than as fixtures.
        with open(ALIAS, "rb") as f:
            self.assertEqual(hashlib.sha256(f.read()).hexdigest()[:12], "f4f87b3c6cf0")
        with open(CLUBS, "rb") as f:
            self.assertEqual(hashlib.sha256(f.read()).hexdigest()[:12], "1490c31b199a")

    def test_a_wrong_schema_is_refused_rather_than_stamped(self):
        import tempfile
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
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
        self.assertEqual(d["matches"][0]["follow_evidence"]["maps_to"], "دوري الدرجة الأولى الإنجليزي")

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
        self.assertEqual(stamp["alias_table_sha256"][:12], "f4f87b3c6cf0")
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


class Fold(unittest.TestCase):
    """Owner 2026-12-08 (parent): a spelling is not a competition.

    The filter compared the centre's string with his list byte for byte, so a hamza or a round label hid a
    competition he follows with nothing on screen to say why. Both sides are folded and a trailing round or stage
    is dropped. The negatives below are the half that matters: folding must not become a substring match, must not
    cut a name in half at a dash that belongs to it, must not overrule an entry that hides a string on purpose, and
    must refuse when two competitions fold onto one string.
    """

    def table(self, followed, entries):
        import tempfile
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        path = os.path.join(tmp, "alias.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"schema": "competition-alias-table/5", "followed": followed, "entries": entries}, f,
                      ensure_ascii=False)
        return path

    def reason(self, comp, path):
        d = doc(row("k", comp))
        ff.apply(d, path, CLUBS)
        return d["matches"][0]

    def test_a_hamza_spelling_finds_his_competition(self):
        m = self.reason("دوري أبطال إفريقيا", ALIAS)          # his list writes أفريقيا
        self.assertEqual(m["follow_reason"], ff.COMPETITION)
        self.assertEqual(m["follow_evidence"]["maps_to"], "دوري أبطال أفريقيا")
        self.assertIn("folded", m["follow_evidence"]["matched_by"])

    def test_the_dless_spelling_of_the_confederation_cup_resolves(self):
        # folding cannot bridge a letter that one spelling carries and the other does not, so this one is written
        # down in the table as a spelling of the same competition
        m = self.reason("كأس الكونفدرالية", ALIAS)
        self.assertEqual(m["follow_reason"], ff.COMPETITION)
        self.assertEqual(m["follow_evidence"]["maps_to"], "كأس الكونفيدرالية")

    def test_a_round_suffix_is_dropped(self):
        m = self.reason("كأس ملك إسبانيا - دور الـ 32", ALIAS)
        self.assertEqual(m["follow_reason"], ff.COMPETITION)
        self.assertEqual(m["follow_evidence"]["maps_to"], "كأس ملك إسبانيا")

    def test_a_stage_suffix_is_dropped(self):
        m = self.reason("الدوري الأوروبي - الجولة 6", ALIAS)
        self.assertEqual(m["follow_reason"], ff.COMPETITION)
        self.assertEqual(m["follow_evidence"]["maps_to"], "الدوري الأوروبي")

    def test_a_taa_marbuta_and_a_ya_fold_too(self):
        self.assertEqual(ff.fold_ar("دورى أبطال آسيا"), ff.fold_ar("دوري أبطال اسيا"))
        self.assertEqual(ff.fold_ar("كأســـاً"), ff.fold_ar("كأسا"))

    def test_a_name_that_only_starts_with_a_followed_one_does_not_match(self):
        m = self.reason("الدوري الإنجليزي للهواة", ALIAS)
        self.assertFalse(m["followed"])

    def test_a_dash_that_belongs_to_the_name_is_not_a_suffix(self):
        path = self.table(["دوري كأس"], [{"centre_string": "دوري كأس - دوري آخر", "maps_to": None,
                                          "rule": "unknown", "render": "hide"}])
        self.assertFalse(self.reason("دوري كأس - دوري آخر", path)["followed"])

    def test_an_entry_that_hides_a_string_beats_the_fold(self):
        path = self.table(["دوري أبطال أفريقيا"],
                          [{"centre_string": "دوري أبطال إفريقيا", "maps_to": None, "rule": "unknown",
                            "render": "hide"}])
        m = self.reason("دوري أبطال إفريقيا", path)
        self.assertFalse(m["followed"])
        self.assertIn("hides this string", m["follow_evidence"]["why"])

    def test_two_competitions_that_fold_onto_one_string_are_refused(self):
        path = self.table(["كأس آسيا", "كاس اسيا"], [])
        m = self.reason("كاس آسيا", path)
        self.assertFalse(m["followed"])
        self.assertIn("ambiguous", m["follow_evidence"]["why"])

    def test_the_recorded_resolutions_are_what_the_resolver_says(self):
        # the table's fold_resolutions is the list a reader trusts instead of re-deriving the fold: it has to be
        # exactly what the code produces, for every string in it
        table = ff.load(ALIAS)
        followed, comp_map, hidden = ({ff.norm(c) for c in table["followed"]},
                                      {ff.norm(e.get("centre_string")): e.get("maps_to")
                                       for e in table["entries"] if e.get("centre_string") and e.get("maps_to")},
                                      {ff.norm(e.get("centre_string")) for e in table["entries"]
                                       if e.get("centre_string") and not e.get("maps_to")})
        self.assertTrue(table.get("fold_resolutions"), "the table records no resolutions")
        for s, rec in table["fold_resolutions"].items():
            target, how = ff.resolve(s, followed, comp_map, hidden)
            self.assertEqual(rec.get("maps_to"), target, s)
            self.assertEqual(rec.get("by"), how, s)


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
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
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
