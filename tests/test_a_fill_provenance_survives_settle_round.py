"""A provenance a fill wrote survives a later pass that has no page.

Owner 2026-12-16 11:45 Cairo. Measured on origin/main 68eb9033, `match_center.json` (872 rows): `round_ar` is empty
on 475. 452 of those have no source at all and are correctly empty. 23 carry `round_ar_previous` and a `round_note`
saying "the page states this one", with `round_ar` null and `round_ar_provenance` absent on all 23.

The cause is in `settle_round`: it wrote `{'source': 'unrecorded', 'witness': 'none'}` whenever no page was passed, so
a pass with no page replaced the witness a fill had just written. `round_witnessed` then found no `read_at_utc`, and
the cell removed the round in the same cycle as `removed_unwitnessed`.

The rule these tests pin: a provenance the row already carries is never replaced by the unrecorded one, a witnessed
round stays witnessed through a page-less pass, and the value is not removed.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import build_match_center as bmc  # noqa: E402

WITNESSED = {
    "source": "filgoal_match_page",
    "source_label": "filgoal page read 2026-12-10T21:00:00Z",
    "source_url": "https://www.filgoal.com/matches/374230",
    "read_at_utc": "2026-12-10T21:00:00Z",
    "as_listed": "الجولة 12",
}


def row(**kw):
    rec = {"match_key": "2026-12-10|17:45|ys:9752|ys:7758", "round_ar": "الجولة 12",
           "round_ar_provenance": dict(WITNESSED)}
    rec.update(kw)
    return rec


class AFillProvenanceSurvives(unittest.TestCase):
    def test_a_page_less_pass_keeps_the_witness(self):
        rec = row()
        bmc.settle_round(rec)
        self.assertEqual(rec.get("round_ar_provenance"), WITNESSED,
                         "a page-less pass replaced the provenance the row carried")

    def test_the_round_stays_witnessed(self):
        rec = row()
        bmc.settle_round(rec)
        self.assertTrue(bmc.round_witnessed(rec),
                        "the round stopped being witnessed after a page-less pass")

    def test_the_round_is_not_removed(self):
        rec = row()
        bmc.settle_round(rec)
        self.assertEqual((rec.get("round_ar") or "").strip(), "الجولة 12",
                         "the round the row carried was removed by a page-less pass")
        self.assertNotEqual(rec.get("round_ar_absent"), bmc.ROUND_ABSENT_REMOVED)

    def test_a_row_with_no_provenance_still_gets_the_unrecorded_one(self):
        rec = {"match_key": "x", "round_ar": "الجولة 5"}
        bmc.settle_round(rec)
        prov = rec.get("round_ar_provenance") or {}
        self.assertEqual(prov.get("source"), "unrecorded",
                         "a row with no provenance at all did not get the unrecorded one")
        self.assertEqual(prov.get("witness"), "none")


if __name__ == "__main__":
    unittest.main()
