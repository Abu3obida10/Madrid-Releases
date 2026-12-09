"""The fixture layer appends to match_channels and can never damage it.

Owner 2026-12-07: the forward horizon thins because nothing in the repo creates a fixture. The layer that fixes it is
merged inside refresh_channels.py, so these tests pin the three things that keep a merge into the file every fixture is
born in from becoming the day's worst mistake: only new keys are appended, an existing row is never touched, and one
invalid row refuses the whole layer instead of landing half of it.
"""
import copy
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import fixture_layer_merge as M  # noqa: E402


def row(key="2026-12-08|18:00|ys:101766|ys:101754", ko="2026-12-08T18:00:00Z", **kw):
    r = {"match_key": key, "date": ko[:10], "kickoff_utc": ko, "competition_ar": "الدوري المصري",
         "home_ar": "الاتحاد السكندري", "away_ar": "الشرقية إنبي",
         "home_team_id": key.split("|")[2].split(":")[1], "away_team_id": key.split("|")[3].split(":")[1],
         "kickoff_state": "single_source", "status": None, "score": None,
         "source": {"feed": "kickoff_map"},
         "country_source": {"home": {"country": "مصر", "status": "observed", "basis": "team page"},
                            "away": {"country": "مصر", "status": "observed", "basis": "team page"}}}
    r.update(kw)
    return r


def layer(rows, refused=None):
    return {"schema": "fixture-layer/1", "rows": rows, "refused": refused or []}


class Merge(unittest.TestCase):
    def test_a_new_key_is_appended_in_the_shape_the_other_created_rows_take(self):
        feed = {"matches": []}
        res = M.merge(feed, layer([row()]))
        self.assertEqual((res["appended"], res["skipped"]), (1, 0), res["problems"])
        r = feed["matches"][0]
        self.assertEqual(r["match_key"], "2026-12-08|18:00|ys:101766|ys:101754")
        # Owner 2026-12-08: the canon states the kickoff the row publishes. It used to drop the Z here, so an
        # appended row's canon disagreed with its own kickoff_utc and the canon-time guard refused the file.
        self.assertEqual(r["canon"], "2026-12-08T18:00:00Z|ys:101766|ys:101754")
        self.assertEqual((r["pairs"], r["broadcasts"]), ([], []), "a new fixture carries no channel claim")
        self.assertEqual(r["channel_state"], "not_yet")
        self.assertIn("fixture_layer.json", r["added_by"])

    def test_a_key_already_present_is_skipped_and_the_row_untouched(self):
        existing = {"match_key": "2026-12-08|18:00|ys:101766|ys:101754", "home": "OLD", "pairs": [{"channel": "X"}]}
        feed = {"matches": [copy.deepcopy(existing)]}
        res = M.merge(feed, layer([row()]))
        self.assertEqual((res["appended"], res["skipped"]), (0, 1))
        self.assertEqual(feed["matches"][0], existing, "an existing row must never be rewritten")

    def test_one_invalid_row_refuses_the_whole_layer(self):
        feed = {"matches": []}
        good, bad = row(), row(key="2026-12-08|20:00|ys:1|ys:2", ko="2026-12-08T22:00:00Z")
        res = M.merge(feed, layer([good, bad]))
        self.assertEqual(res["appended"], 0, "a half-merged layer is worse than none")
        self.assertEqual(feed["matches"], [])
        self.assertTrue(any("disagrees with kickoff_utc" in p for p in res["problems"]), res["problems"])

    def test_a_supplied_country_needs_a_stated_basis(self):
        feed = {"matches": []}
        r = row()
        r["country_source"]["home"] = {"country": "مصر", "status": "supplied", "basis": ""}
        res = M.merge(feed, layer([r]))
        self.assertEqual(res["appended"], 0)
        self.assertTrue(any("supplied with basis" in p for p in res["problems"]), res["problems"])

    def test_a_side_with_no_country_is_accepted_only_with_a_stated_reason(self):
        """A continental competition does not judge a country: null with a state is honest, silence is not."""
        feed = {"matches": []}
        r = row()
        r["country_source"]["away"] = {"country": None, "status": "not_judged",
                                       "basis": "competition 'دوري أبطال أوروبا' is continental, so country is not judged"}
        res = M.merge(feed, layer([r]))
        self.assertEqual((res["appended"], res["problems"]), (1, []), res["problems"])

        feed2 = {"matches": []}
        r2 = row()
        r2["country_source"]["away"] = {"country": None, "status": "not_judged", "basis": ""}
        res2 = M.merge(feed2, layer([r2]))
        self.assertEqual(res2["appended"], 0)
        self.assertTrue(any("no country and no stated reason" in p for p in res2["problems"]))

    def test_the_refused_list_is_carried_as_a_number_every_run(self):
        res = M.merge({"matches": []}, layer([], refused=[{"reason": "not men's football"}] * 25))
        self.assertEqual(res["refused"], 25)

    def test_a_retired_key_is_never_appended(self):
        """Owner 2026-12-07: a key a row has been moved away from is not a new fixture."""
        f = {"matches": [{"match_key": "2026-12-27|18:00|ys:101754|ys:687954",
                          "legacy_keys": ["2026-12-27|15:00|ys:101754|ys:687954"]}]}
        lay = {"schema": "fixture-layer/1", "rows": [
            row(key="2026-12-27|15:00|ys:101754|ys:687954", ko="2026-12-27T15:00:00Z")]}
        res = M.merge(f, lay)
        self.assertEqual(res["problems"], [])
        self.assertEqual(res["appended"], 0)
        self.assertEqual(res["retired"], 1)
        self.assertEqual(len(f["matches"]), 1)

    def test_a_corrected_time_rekeys_instead_of_appending(self):
        """Owner 2026-12-09: the time and its reading move together - so a correction brings the reading."""
        f = {"matches": [{"match_key": "2026-12-27|15:00|ys:101754|ys:687954", "date": "2026-12-27",
                          "kickoff_utc": "2026-12-27T15:00:00Z", "legacy_keys": []}]}
        lay = {"schema": "fixture-layer/1", "rows": [
            row(key="2026-12-27|18:00|ys:101754|ys:687954", ko="2026-12-27T18:00:00Z",
                kickoff_sources=[{"url": "https://www.ysscores.com/en/live/101754",
                                  "read_at_utc": "2026-12-09T05:00:00Z",
                                  "value_utc": "2026-12-27T18:00:00Z"}])]}
        res = M.merge(f, lay)
        self.assertEqual(res["problems"], [])
        self.assertEqual(res["refused"], 0)
        self.assertEqual(res["appended"], 0)
        self.assertEqual(res["rekeyed"], 1)
        self.assertEqual(len(f["matches"]), 1)
        self.assertEqual(f["matches"][0]["match_key"], "2026-12-27|18:00|ys:101754|ys:687954")
        # the reading that moved the time stays on the row, beside whatever it already had
        self.assertEqual(len(f["matches"][0]["kickoff_sources"]), 1)
        self.assertEqual(f["matches"][0]["kickoff_sources"][0]["value_utc"], "2026-12-27T18:00:00Z")

    def test_an_na_key_that_carries_a_time_is_refused(self):
        """Owner 2026-12-09 (parent): NA is the shape for a row with NO announced time. An NA key beside a
        kickoff_utc publishes a time and hides it from the key, so the layer is refused and never becomes a row."""
        f = {"matches": [{"match_key": "2026-12-27|18:00|ys:101754|ys:687954", "date": "2026-12-27",
                          "kickoff_utc": "2026-12-27T18:00:00Z", "legacy_keys": []}]}
        lay = {"schema": "fixture-layer/1", "rows": [
            row(key="2026-12-27|NA|ys:101754|ys:687954", ko="2026-12-27T18:00:00Z")]}
        res = M.merge(f, lay)
        self.assertEqual(res["rekeyed"], 0)
        self.assertTrue(any("publishes no time" in p for p in res["problems"]), res["problems"])
        self.assertEqual(f["matches"][0]["match_key"], "2026-12-27|18:00|ys:101754|ys:687954")

    def test_an_honest_na_row_never_removes_a_published_time(self):
        """Owner 2026-12-09 (parent): the NA row is valid now, so the refusal has to come from the move branch - a
        published time is not removed by a layer row that publishes none, and the key stays what it was."""
        f = {"matches": [{"match_key": "2026-12-27|18:00|ys:101754|ys:687954", "date": "2026-12-27",
                          "kickoff_utc": "2026-12-27T18:00:00Z", "legacy_keys": []}]}
        r = row(key="2026-12-27|NA|ys:101754|ys:687954", ko="2026-12-27T18:00:00Z")
        r.update({"kickoff_utc": None, "kickoff_time_unknown": True, "kickoff_state": "not_announced",
                  "kickoff_reason_ar": "الخريطة ما فيهاش وقت مؤكد للماتش"})
        res = M.merge(f, {"schema": "fixture-layer/1", "rows": [r]})
        self.assertEqual(res["problems"], [], res["problems"])
        self.assertEqual((res["rekeyed"], res["refused"]), (0, 1), res)
        self.assertEqual(f["matches"][0]["kickoff_utc"], "2026-12-27T18:00:00Z")
        self.assertEqual(f["matches"][0]["match_key"], "2026-12-27|18:00|ys:101754|ys:687954")

    def test_a_row_whose_canon_disagrees_with_its_kickoff_is_not_rekeyed(self):
        """Owner 2026-12-09: one row cannot publish two times; the app reads kickoff_utc and shows midnight."""
        f = {"matches": [{"match_key": "2026-12-27|18:00|ys:101754|ys:687954", "date": "2026-12-27",
                          "kickoff_utc": "2026-12-27T18:00:00Z",
                          "canon": "2026-12-27T20:00:00Z|ys:101754|ys:687954", "legacy_keys": []}]}
        lay = {"schema": "fixture-layer/1", "rows": [
            row(key="2026-12-27|20:00|ys:101754|ys:687954", ko="2026-12-27T20:00:00Z")]}
        res = M.merge(f, lay)
        self.assertEqual(res["rekeyed"], 0)
        self.assertEqual(res["refused"], 1)
        self.assertIn("two times", res["refusals"][0])
        self.assertEqual(f["matches"][0]["kickoff_utc"], "2026-12-27T18:00:00Z")
        self.assertEqual(f["matches"][0]["match_key"], "2026-12-27|18:00|ys:101754|ys:687954")

    def test_a_correction_with_no_reading_is_refused_and_the_row_keeps_its_time(self):
        """Owner 2026-12-09: the time and its evidence move together or neither moves."""
        f = {"matches": [{"match_key": "2026-12-27|15:00|ys:101754|ys:687954", "date": "2026-12-27",
                          "kickoff_utc": "2026-12-27T15:00:00Z", "legacy_keys": []}]}
        lay = {"schema": "fixture-layer/1", "rows": [
            row(key="2026-12-27|18:00|ys:101754|ys:687954", ko="2026-12-27T18:00:00Z")]}
        res = M.merge(f, lay)
        self.assertEqual(res["problems"], [])
        self.assertEqual(res["rekeyed"], 0)
        self.assertEqual(res["appended"], 0)
        self.assertEqual(res["refused"], 1)
        self.assertEqual(len(res["refusals"]), 1)
        self.assertIn("move together or neither moves", res["refusals"][0])
        self.assertEqual(len(f["matches"]), 1)
        self.assertEqual(f["matches"][0]["match_key"], "2026-12-27|15:00|ys:101754|ys:687954")
        self.assertEqual(f["matches"][0]["kickoff_utc"], "2026-12-27T15:00:00Z")
        self.assertEqual(f["matches"][0]["legacy_keys"], [])


class AnNAKeyNamesAFixtureWithNoAnnouncedTime(unittest.TestCase):
    """Owner 2026-12-09 (parent): `date|NA|ys:H|ys:A` is the honest key for a fixture whose kickoff nobody announced,
    and every pattern in this file asked for HH:MM. An NA row therefore could not be matched to the fixture it
    belongs to, and the file grew a second row for it - the duplicate on the device this file exists to prevent.
    """

    def na_row(self, **kw):
        r = row(key="2026-12-10|NA|ys:101752|ys:101745", ko="2026-12-10T18:00:00Z")
        r.update({"match_key": "2026-12-10|NA|ys:101752|ys:101745", "date": "2026-12-10", "kickoff_utc": None,
                  "kickoff_time_unknown": True, "kickoff_state": "not_announced",
                  "kickoff_reason_ar": "الخريطة ما فيهاش وقت مؤكد للماتش"})
        r.update(kw)
        return r

    def test_the_pair_resolves_from_an_na_key(self):
        self.assertEqual(M.id_pair("2026-12-10|NA|ys:101752|ys:101745"), ("101752", "101745"))

    def test_a_timed_key_still_gives_its_pair(self):
        self.assertEqual(M.id_pair("2026-12-08|18:00|ys:101766|ys:101754"), ("101766", "101754"))

    def test_validate_accepts_a_row_that_states_why_the_time_is_unknown(self):
        self.assertEqual(M.validate(layer([self.na_row()]), {"matches": []}), [])

    def test_validate_refuses_an_na_key_that_carries_a_time(self):
        problems = M.validate(layer([self.na_row(kickoff_utc="2026-12-10T18:00:00Z")]), {"matches": []})
        self.assertTrue(any("publishes no time" in p for p in problems), problems)

    def test_validate_refuses_an_na_key_with_no_reason(self):
        problems = M.validate(layer([self.na_row(kickoff_reason_ar="")]), {"matches": []})
        self.assertTrue(any("must state why" in p for p in problems), problems)

    def test_an_na_row_does_not_become_a_second_row_for_a_fixture_the_file_keys(self):
        feed = {"matches": [{"match_key": "2026-12-10|18:00|ys:101752|ys:101745",
                             "kickoff_utc": "2026-12-10T18:00:00Z", "date": "2026-12-10"}]}
        res = M.merge(feed, layer([self.na_row()]))
        self.assertEqual(len(feed["matches"]), 1, "the layer appended a second row for one fixture")
        self.assertEqual(res["appended"], 0, res)
        self.assertEqual(res["refused"], 1, res)

    def test_an_na_row_with_no_row_in_the_file_is_appended_with_its_reason(self):
        feed = {"matches": []}
        res = M.merge(feed, layer([self.na_row()]))
        self.assertEqual(res["appended"], 1, res["problems"])
        r = feed["matches"][0]
        self.assertEqual(r["match_key"], "2026-12-10|NA|ys:101752|ys:101745")
        self.assertIsNone(r["kickoff_utc"])
        self.assertIsNone(r["canon"], "a row that publishes no time states no canon")
        self.assertTrue(r["kickoff_time_unknown"])
        self.assertEqual(r["kickoff_state"], "not_announced")
        self.assertTrue(str(r["kickoff_reason_ar"]).strip())


if __name__ == "__main__":
    unittest.main()
