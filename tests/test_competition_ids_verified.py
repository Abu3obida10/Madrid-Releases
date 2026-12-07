"""The hand-verified competition ids: one id at a time, and nothing drops out of the tables file.

Owner 2026-12-07: 17 competitions sat as unreachable, 14 of them because a name search found nothing, and the app showed
nothing for them. The fix is not a fuzzy match: each id here was checked against 365scores' own competition record and
standings response for that id, and a competition whose table 365 does not serve is recorded as no_table with its reason.
These tests keep that shape honest: the ids stay unique and evidenced, the canonical map takes an id only from this file,
and every competition the feed names is either linked or explicitly unreachable in the tables build.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

VERIFIED = os.path.join(ROOT, "data", "competition_ids_verified.json")
CANON = os.path.join(ROOT, "data", "competition_canonical.json")


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


class VerifiedIds(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = load(VERIFIED)
        cls.entries = cls.doc.get("entries") or []

    def test_every_entry_names_its_competition_and_its_evidence(self):
        for e in self.entries:
            self.assertTrue(e.get("feed_name"), e)
            self.assertTrue(str(e.get("competition_id") or "").isdigit(), e)
            self.assertTrue(e.get("answered_name_ar"), e)
            self.assertIn(e.get("status"), ("table", "no_table"), e)
            ev = " ".join(e.get("evidence") or [])
            self.assertIn("competitions=%s" % e["competition_id"], ev, e)
            self.assertIn("standings/?", ev, e)
            self.assertTrue(e.get("note"), e)

    def test_no_id_is_used_twice(self):
        ids = [e["competition_id"] for e in self.entries]
        self.assertEqual(len(ids), len(set(ids)), "two competitions claim the same 365 id")

    def test_a_table_entry_says_how_many_rows_it_saw(self):
        for e in self.entries:
            if e["status"] == "table":
                self.assertGreater(e.get("table_rows") or 0, 0, e)
            else:
                self.assertEqual(e.get("table_rows") or 0, 0, e)

    def test_the_canonical_map_takes_an_id_only_from_here(self):
        by_name = {e["feed_name"]: e["competition_id"] for e in self.entries}
        for c in load(CANON).get("competitions") or []:
            if "verified by hand" in (c.get("identity_source") or ""):
                self.assertIn(c["name_ar"], by_name, c["name_ar"])
                self.assertEqual(c.get("c365_id"), by_name[c["name_ar"]], c["name_ar"])

    def test_nothing_the_feed_names_drops_out_of_the_tables_build(self):
        import build_competition_tables as B
        linked = {row[0] for row in B.LINK}
        for c in load(CANON).get("competitions") or []:
            name = c.get("name_ar")
            self.assertTrue(name in linked or name in B.UNREACHABLE,
                            "%s is neither linked nor listed as unreachable, so it would vanish" % name)


if __name__ == "__main__":
    unittest.main()
