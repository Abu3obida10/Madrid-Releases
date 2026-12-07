"""The expected-lineups builder maps a 365scores game page into the shape the shards read.

Owner 2026-12-07 (parent): nothing in the repo wrote expected_lineups.json, so the day shards published
`unavailable` for most fixtures. The dangerous part of a builder like this is the status word: 365 writes
"مؤكد" for a confirmed XI and "ليس مؤكد" for an expected one, and the second string contains the first, so a
substring test serves a predicted XI as a team sheet. That is pinned here, with the player mapping and the
"no XI is a state, never an empty array" rule.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import build_expected_lineups as builder  # noqa: E402


def member(pid, pos, status, name="لاعب", athlete=None, shirt=7):
    return {"id": pid, "statusText": status, "position": {"id": pos, "name": "x"},
            "yardFormation": {"line": 1, "fieldPosition": 1}}


def members(*ids):
    return [{"id": i, "athleteId": 100 + i, "name": "لاعب %d" % i, "jerseyNumber": i % 30,
             "imageVersion": 3} for i in ids]


def competitor(name="فريق", cid=10, status="مؤكد", formation="4-2-3-1", rows=None):
    return {"id": cid, "name": name,
            "lineups": {"status": status, "formation": formation, "hasFieldPositions": True,
                        "members": rows if rows is not None else
                        [member(i, 1, "Starting") for i in range(1, 12)]
                        + [member(20, 2, "Substitute"), member(21, 0, "Management")]}}


class Status(unittest.TestCase):
    def test_an_expected_xi_is_not_confirmed(self):
        rows = [member(i, 2, "Starting") for i in range(1, 12)]
        s = builder.side(competitor(status="ليس مؤكد", rows=rows), members(*range(1, 12)), None)
        self.assertEqual(s["status"], "predicted")
        self.assertEqual(s["status_label_ar"], "متوقعة")
        self.assertEqual(s["status_source_ar"], "ليس مؤكد")

    def test_a_confirmed_xi_is_confirmed(self):
        rows = [member(i, 2, "Starting") for i in range(1, 12)]
        s = builder.side(competitor(status="مؤكد", rows=rows), members(*range(1, 12)), None)
        self.assertEqual(s["status"], "confirmed")
        self.assertEqual(s["status_label_ar"], "مؤكدة")

    def test_no_starters_is_none_and_never_an_empty_list(self):
        rows = [member(20, 2, "Substitute")]
        self.assertIsNone(builder.side(competitor(rows=rows), members(20), None))


class Players(unittest.TestCase):
    def test_starters_and_bench_are_split_and_management_is_dropped(self):
        rows = ([member(i, 2, "Starting") for i in range(1, 12)]
                + [member(20, 3, "Substitute"), member(21, 0, "Management")])
        s = builder.side(competitor(rows=rows), members(*range(1, 12), 20, 21), None)
        self.assertEqual(len(s["starters"]), 11)
        self.assertEqual(len(s["bench"]), 1)
        self.assertNotIn(21, [p["player_id"] for p in s["starters"] + s["bench"]])

    def test_each_player_carries_the_arabic_name_and_a_photo(self):
        rows = [member(i, 2, "Starting") for i in range(1, 12)]
        s = builder.side(competitor(rows=rows), members(*range(1, 12)), None)
        p = s["starters"][0]
        self.assertEqual(p["name_ar"], "لاعب 1")
        self.assertEqual(p["name_ar_source"], "365scores")
        self.assertEqual(p["position"], "DF")
        self.assertTrue(p["photo"].startswith("https://imagecache.365scores.com/"))

    def test_first_seen_is_carried_not_refreshed(self):
        rows = [member(i, 2, "Starting") for i in range(1, 12)]
        s = builder.side(competitor(rows=rows), members(*range(1, 12)),
                         {"first_seen_utc": "2026-12-01T00:00:00+00:00"})
        self.assertEqual(s["first_seen_utc"], "2026-12-01T00:00:00+00:00")

    def test_the_side_names_its_source_page(self):
        rows = [member(i, 2, "Starting") for i in range(1, 12)]
        s = builder.side(competitor(rows=rows), members(*range(1, 12)), None)
        self.assertEqual(s["source"], "365scores")
        self.assertTrue(s["single_source"])


if __name__ == "__main__":
    unittest.main()


class Folding(unittest.TestCase):
    """Folding is a comparison aid, one way, and it never reaches a published name."""

    def test_persian_and_hamza_letters_fold(self):
        self.assertEqual(builder.fold("تراکتورسازي"), builder.fold("تراكتورسازي"))
        self.assertEqual(builder.fold("أحمد"), builder.fold("احمد"))
        self.assertEqual(builder.fold("مكة"), builder.fold("مكه"))

    def test_folding_is_one_way_and_the_input_is_untouched(self):
        name = "تراکتورسازي"
        builder.fold(name)
        self.assertEqual(name, "تراکتورسازي")

    def test_folding_joins_the_convention_pairs_and_leaves_the_rest_alone(self):
        import backfill_scores as b365
        # a kaf written in persian letters is the same club: folding makes the two names identical
        ours, theirs = "تراكتورسازي", "تراکتورسازي"
        self.assertNotEqual(ours, theirs)
        self.assertEqual(builder.fold(ours), builder.fold(theirs))
        self.assertEqual(builder.sim(ours, theirs), 1.0)
        # and folding does not invent a match for a name that is simply a different spelling
        self.assertLess(b365.team_sim("مالاجا", "مالقا"), 0.85)
        self.assertLess(builder.sim("مالاجا", "مالقا"), 0.85)

    def test_a_pair_folding_cannot_reach_stays_below_the_bar(self):
        import backfill_scores as b365
        # ج against غ is a different letter, not a convention: only a recorded alias can join these two
        self.assertLess(builder.sim("جوزتيبي", "غوز تبة"), 0.85)
        self.assertLess(b365.team_sim("جوزتيبي", "غوز تبة"), 0.85)

    def test_a_recorded_alias_is_honoured_and_an_unknown_one_is_not(self):
        self.assertIsNone(builder.alias("لا يوجد"))
        builder.ALIASES["مالقا"] = "مالاجا"
        try:
            self.assertGreater(builder.sim("مالاجا", "مالقا"), 0.9)
        finally:
            builder.ALIASES.pop("مالقا", None)

    def test_the_published_side_keeps_the_spelling_the_source_printed(self):
        rows = [member(i, 2, "Starting") for i in range(1, 12)]
        s = builder.side(competitor(name="تراکتورسازي", rows=rows), members(*range(1, 12)), None)
        self.assertEqual(s["team_name_ar"], "تراکتورسازي")


class Aliases(unittest.TestCase):
    """A recorded alias is proof of one club, and a youth side is never merged into a senior one."""

    def test_no_alias_points_at_a_youth_side(self):
        # 365scores prints the senior name for under-17 sides; recording one would merge a youth team into the
        # senior team, which is a wrong club rather than a spelling difference
        bad = [(k, v) for k, v in builder.ALIASES.items() if 'تحت' in str(v)]
        self.assertEqual(bad, [])

    def test_the_refusal_is_written_down_in_the_record(self):
        doc = builder.json.load(open(builder.ALIAS_PATH, encoding='utf-8'))
        self.assertIn('under-17', doc.get('refused_on_purpose') or '')
        self.assertIn('youth', doc.get('refused_on_purpose') or '')
