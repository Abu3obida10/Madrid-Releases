"""The gate measures the age of the match data, not the age of the file that carries it.

Owner 2026-12-14 (parent): `live_ticks.json` is rebuilt on every request, so its serve clock moves even when not
one row behind it was re-read. A gate that read that clock called a frozen screen fresh. These are the four states
the document can be in, and the one number that says whether the score on it is current.
"""
import os
import sys
import unittest
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

import freshness_gate as G  # noqa: E402

NOW = datetime(2026, 12, 14, 2, 0, 0, tzinfo=timezone.utc)


def _entry():
    return next(e for e in G.REGISTRY if e["name"] == "live_ticks")


def _doc(**kw):
    doc = {"generated_utc": "2026-12-14T01:59:00Z", "served_at_utc": "2026-12-14T02:00:00Z",
           "source_read_utc": "2026-12-14T01:59:00Z", "source_read_ok": True, "matches": {}}
    doc.update(kw)
    return doc


def _row(**kw):
    row = {"status": "LIVE", "score_read_age_s": 30, "read_at_utc": "2026-12-14T01:59:30Z"}
    row.update(kw)
    return row


class TheHeaderClockIsNotTheDataClock(unittest.TestCase):

    def test_a_fresh_serve_clock_does_not_make_an_old_read_fresh(self):
        # the defect: served_at_utc is now, source_read_utc is five hours old
        doc = _doc(served_at_utc="2026-12-14T02:00:00Z", source_read_utc="2026-12-13T21:00:00Z")
        row = G.evaluate(_entry(), doc, NOW)
        self.assertEqual("RED", row["state"])
        self.assertEqual(5.0, row["age_h"])

    def test_the_key_is_absent(self):
        absent = dict(_doc())
        absent.pop("source_read_utc")
        row = G.evaluate(_entry(), absent, NOW)
        self.assertEqual("REFUSED", row["state"])
        self.assertEqual(G.NOT_FRESH_ABSENT, row["not_fresh"])

    def test_the_key_is_present_and_null(self):
        row = G.evaluate(_entry(), _doc(source_read_utc=None), NOW)
        self.assertEqual("REFUSED", row["state"])
        self.assertEqual(G.NOT_FRESH_NULL, row["not_fresh"])

    def test_the_newest_read_failed(self):
        row = G.evaluate(_entry(), _doc(source_read_ok=False), NOW)
        self.assertEqual("RED", row["state"])
        self.assertEqual(G.NOT_FRESH_READ_FAILED, row["not_fresh"])

    def test_the_three_states_are_three_different_tokens(self):
        absent = dict(_doc())
        absent.pop("source_read_utc")
        got = {
            G.evaluate(_entry(), absent, NOW).get("not_fresh"),
            G.evaluate(_entry(), _doc(source_read_utc=None), NOW).get("not_fresh"),
            G.evaluate(_entry(), _doc(source_read_ok=False), NOW).get("not_fresh"),
        }
        self.assertEqual({G.NOT_FRESH_ABSENT, G.NOT_FRESH_NULL, G.NOT_FRESH_READ_FAILED}, got)

    def test_a_failed_newest_read_is_red_however_young_the_stamp_is(self):
        row = G.evaluate(_entry(), _doc(source_read_ok=False), NOW)
        self.assertEqual("RED", row["state"])
        self.assertIn("newest read attempt failed", row["why"])


class TheRowsCarryTheirOwnAge(unittest.TestCase):

    def test_a_live_row_past_the_app_gate_turns_the_entry_red(self):
        doc = _doc(matches={"k1": _row(score_read_age_s=400)})
        got = G.evaluate_rows(_entry(), doc, NOW)
        self.assertEqual("RED", got["state"])
        self.assertEqual(1, got["over_gate"])
        self.assertEqual(400, got["oldest_age_s"])

    def test_a_live_row_with_no_read_at_all_is_unmeasured_not_fresh(self):
        row = _row()
        row.pop("score_read_age_s")
        row.pop("read_at_utc")
        got = G.evaluate_rows(_entry(), doc=_doc(matches={"k1": row}), now=NOW)
        self.assertEqual("REFUSED", got["state"])
        self.assertEqual(1, got["unmeasured"])

    def test_a_finished_match_is_not_stale_it_is_over(self):
        doc = _doc(matches={"k1": _row(status="FT", score_read_age_s=90000)})
        got = G.evaluate_rows(_entry(), doc, NOW)
        self.assertEqual("ok", got["state"])
        self.assertEqual(0, got["in_play"])

    def test_the_read_field_is_used_when_the_age_is_missing(self):
        row = _row()
        row.pop("score_read_age_s")
        row["read_at_utc"] = "2026-12-14T01:56:00Z"
        got = G.evaluate_rows(_entry(), doc=_doc(matches={"k1": row}), now=NOW)
        self.assertEqual("RED", got["state"])
        self.assertEqual(240, got["oldest_age_s"])


if __name__ == "__main__":
    unittest.main()
