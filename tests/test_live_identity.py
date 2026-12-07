"""A live row's canon, built only from what the row already states.

Owner 2026-12-07: fourteen served match_live rows carried both ids and no canon. The centre derives a null id from
canon (build_match_center.py:348), so those fourteen were filled on the live side and blind on the centre side - the
hole the Orlando row had, fourteen times. A canon is built from a kickoff the row states and the ids it carries, and
from nothing else: a postponed row has no kickoff, so it gets no canon rather than a guessed one.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import live_identity as L  # noqa: E402


class RowCanon(unittest.TestCase):
    def test_both_ids_and_a_kickoff_make_a_canon(self):
        row = {"kickoff_utc": "2026-11-29T16:00:00Z"}
        self.assertEqual(L.row_canon(row, "ys:101745", "ys:101667"),
                         "2026-11-29T16:00:00|ys:101745|ys:101667")

    def test_a_postponed_row_gets_no_canon(self):
        self.assertIsNone(L.row_canon({"kickoff_utc": None, "status": "postponed"}, "ys:7866", "ys:207873"))

    def test_one_missing_id_is_not_enough(self):
        self.assertIsNone(L.row_canon({"kickoff_utc": "2026-11-29T16:00:00Z"}, "ys:7866", None))

    def test_the_ids_the_canon_names_are_the_ids_the_row_carries(self):
        row = {"kickoff_utc": "2026-12-01T12:15:00Z"}
        canon = L.row_canon(row, "ys:165228", "ys:133900")
        self.assertEqual(L.row_ids({}, {"canon": canon}), ("ys:165228", "ys:133900"))


if __name__ == "__main__":
    unittest.main()
