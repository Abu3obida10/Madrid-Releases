"""A live row's canon, built only from what the row already states.

Owner 2026-12-07: fourteen served match_live rows carried both ids and no canon. The centre derives a null id from
canon (build_match_center.py:348), so those fourteen were filled on the live side and blind on the centre side - the
hole the Orlando row had, fourteen times. A canon is built from a kickoff the row states and the ids it carries, and
from nothing else: a postponed row has no kickoff, so it gets no canon rather than a guessed one.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import live_identity as L  # noqa: E402


class RowCanon(unittest.TestCase):
    def test_both_ids_and_a_kickoff_make_a_canon(self):
        # 2026-12-08 (parent): the canon's time is the kickoff the row publishes, in the one form every lane
        # writes. This test used to pin the Z being dropped here, which is exactly the divergence it now prevents.
        row = {"kickoff_utc": "2026-11-29T16:00:00Z"}
        self.assertEqual(L.row_canon(row, "ys:101745", "ys:101667"),
                         "2026-11-29T16:00:00Z|ys:101745|ys:101667")

    def test_a_postponed_row_gets_no_canon(self):
        self.assertIsNone(L.row_canon({"kickoff_utc": None, "status": "postponed"}, "ys:7866", "ys:207873"))

    def test_one_missing_id_is_not_enough(self):
        self.assertIsNone(L.row_canon({"kickoff_utc": "2026-11-29T16:00:00Z"}, "ys:7866", None))

    def test_the_ids_the_canon_names_are_the_ids_the_row_carries(self):
        row = {"kickoff_utc": "2026-12-01T12:15:00Z"}
        canon = L.row_canon(row, "ys:165228", "ys:133900")
        self.assertEqual(L.row_ids({}, {"canon": canon}), ("ys:165228", "ys:133900"))


class Rekey(unittest.TestCase):
    """A live row moves to the channel row's current key, and nothing but the key changes.

    Owner 2026-12-07: not one live row joined the centre by its own key - all 232 that joined at all did so through
    legacy_keys, a lookup nobody performs. The mapping is the tree's own statement that two keys mean one fixture.
    """

    CH = [
        {"match_key": "2026-11-29|16:00|ys:101745|ys:101667",
         "legacy_keys": ["2026-11-29|16:00|al-ahly-egypt|primeiro-de-agosto"]},
        # a first leg and a return leg with the sides swapped: one legacy key, two channel rows
        {"match_key": "2026-12-20|16:00|ys:101745|ys:102049", "legacy_keys": ["2026-12-20|16:00|al-ahly|raja"]},
        {"match_key": "2027-01-08|17:00|ys:102049|ys:101745", "legacy_keys": ["2026-12-20|16:00|al-ahly|raja"]},
    ]

    def row(self, key, **kw):
        r = {"match_key": key, "status": "finished", "score_home": 2, "score_away": 1,
             "kickoff_utc": "2026-11-29T16:00:00Z", "home_id": "ys:101745", "away_id": "ys:101667",
             "canon": "2026-11-29T16:00:00|ys:101745|ys:101667"}
        r.update(kw)
        return r

    def test_a_legacy_keyed_row_moves_and_keeps_what_it_was_called(self):
        rows = [self.row("2026-11-29|16:00|al-ahly-egypt|primeiro-de-agosto")]
        before = json.loads(json.dumps(rows[0]))
        moved, ambiguous, unjoinable, collisions = L.rekey_rows(rows, self.CH)
        self.assertEqual(rows[0]["match_key"], "2026-11-29|16:00|ys:101745|ys:101667")
        self.assertEqual(rows[0]["rekeyed_from"], "2026-11-29|16:00|al-ahly-egypt|primeiro-de-agosto")
        self.assertEqual(len(moved), 1)
        # nothing else changed: no time, status, score, canon or id
        for k in ("status", "score_home", "score_away", "kickoff_utc", "home_id", "away_id", "canon"):
            self.assertEqual(rows[0][k], before[k], k)

    def test_an_ambiguous_key_is_left_exactly_as_it_is(self):
        rows = [self.row("2026-12-20|16:00|al-ahly|raja")]
        moved, ambiguous, unjoinable, collisions = L.rekey_rows(rows, self.CH)
        self.assertEqual(rows[0]["match_key"], "2026-12-20|16:00|al-ahly|raja")
        self.assertNotIn("rekeyed_from", rows[0])
        self.assertEqual(moved, [])
        self.assertEqual(len(ambiguous), 1)
        self.assertEqual(len(L.ambiguous_keys(self.CH)["2026-12-20|16:00|al-ahly|raja"]), 2)

    def test_a_key_no_channel_row_claims_is_left_alone_and_counted(self):
        rows = [self.row("2026-12-05|15:00|manchester-united|coventry-city")]
        moved, ambiguous, unjoinable, collisions = L.rekey_rows(rows, self.CH)
        self.assertEqual(rows[0]["match_key"], "2026-12-05|15:00|manchester-united|coventry-city")
        self.assertEqual(unjoinable, ["2026-12-05|15:00|manchester-united|coventry-city"])

    def test_a_row_already_on_its_current_key_is_not_counted(self):
        rows = [self.row("2026-11-29|16:00|ys:101745|ys:101667")]
        moved, ambiguous, unjoinable, collisions = L.rekey_rows(rows, self.CH)
        self.assertEqual((moved, unjoinable), ([], []))
        self.assertNotIn("rekeyed_from", rows[0])

    def test_a_target_that_is_already_in_the_file_is_not_merged_into(self):
        rows = [self.row("2026-11-29|16:00|al-ahly-egypt|primeiro-de-agosto"),
                self.row("2026-11-29|16:00|ys:101745|ys:101667", status="live")]
        moved, ambiguous, unjoinable, collisions = L.rekey_rows(rows, self.CH)
        self.assertEqual(rows[0]["match_key"], "2026-11-29|16:00|al-ahly-egypt|primeiro-de-agosto")
        self.assertEqual(len(collisions), 1)
        self.assertEqual(len(rows), 2)


if __name__ == "__main__":
    unittest.main()


class RowKey(unittest.TestCase):
    """Owner 2026-12-07 (parent): the key comes from the ids when the row has them, and only falls back to the name
    shape when it does not. 262 of 285 served rows carried a non-null ys_match_id and still keyed on club names, so
    4 joined the centre by their own key and 277 only through legacy_keys."""

    OLD = '2026-11-29|16:00|al-ahly-egypt|primeiro-de-agosto'

    def test_both_ids_and_a_kickoff_key_on_the_ids(self):
        self.assertEqual(
            L.row_key('2026-11-29', '2026-11-29T16:00:00Z', 'ys:101605', 'ys:101667', self.OLD),
            ('2026-11-29|16:00|ys:101605|ys:101667', 'ys'))

    def test_a_row_without_ids_keeps_the_key_it_had(self):
        self.assertEqual(L.row_key('2026-11-29', '2026-11-29T16:00:00Z', None, None, self.OLD), (self.OLD, 'name'))

    def test_a_row_without_a_kickoff_keeps_the_key_it_had(self):
        self.assertEqual(L.row_key('2026-11-29', None, 'ys:101605', 'ys:101667', self.OLD), (self.OLD, 'name'))

    def test_a_row_with_no_key_and_no_ids_has_no_key(self):
        self.assertEqual(L.row_key('2026-11-29', '2026-11-29T16:00:00Z', None, None, None), (None, None))

    def test_the_key_is_formatted_by_match_identity_and_nowhere_else(self):
        import match_identity as M
        k, _ = L.row_key('2026-12-07', '2026-12-07T18:15:00Z', 'ys:101614', 'ys:102145')
        self.assertEqual(k, M.match_key('2026-12-07', '2026-12-07T18:15:00Z', 'ys:101614', 'ys:102145'))

    def test_the_date_falls_back_to_the_kickoff(self):
        k, shape = L.row_key(None, '2026-12-07T18:15:00Z', 'ys:101614', 'ys:102145')
        self.assertEqual((k, shape), ('2026-12-07|18:15|ys:101614|ys:102145', 'ys'))
