"""A postponed fixture keeps its row, its key, its date and its identity, and loses only its kickoff.

Owner 2026-12-07 (parent), option (b): a postponed fixture does not appear in any day list, today's included,
until the competition announces a new date. It is excluded by its STATUS, never by losing its date. The row stays
in match_center.json with status postponed, kickoff_utc null, the reason and the source that said so, so the card
can show مؤجلة where the kickoff time would be and nothing can render a time the fixture does not have.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import build_match_center as centre  # noqa: E402

RECORD = os.path.join(ROOT, "data", "postponements.json")


def record():
    return json.load(open(RECORD, encoding="utf-8"))


def row(match_key, date="2026-12-07", kickoff="2026-12-07T17:00:00Z", status="not_started"):
    return {"match_key": match_key, "date": date, "kickoff_utc": kickoff, "status": status,
            "competition_ar": "الدوري المغربي", "home_ar": "أ", "away_ar": "ب"}


class Record(unittest.TestCase):
    def test_every_entry_names_a_reason_and_a_source(self):
        bad = [r.get("match_key") for r in record()["rows"]
               if not (r.get("reason_ar") or "").strip() or not (r.get("source_label") or "").strip()]
        self.assertEqual(bad, [], "a postponement with no reason or no source cannot be published")

    def test_no_match_key_appears_twice(self):
        keys = [r["match_key"] for r in record()["rows"]]
        self.assertEqual(sorted(keys), sorted(set(keys)))

    def test_the_rule_is_written_down(self):
        text = record().get("rule") or ""
        self.assertIn("excluded from day lists by its status", text)
        self.assertIn("never by losing its date", text)

    def test_nine_rows_are_recorded(self):
        self.assertEqual(len(record()["rows"]), 9)

    def test_the_two_older_postponed_rows_are_named_too(self):
        keys = {r["match_key"] for r in record()["rows"]}
        self.assertIn("2026-12-06|15:45|ys:10217|ys:10218", keys)
        self.assertIn("2026-12-23|18:00|ys:8638|ys:8563", keys)


class Applied(unittest.TestCase):
    def test_a_postponed_row_keeps_its_key_and_date_and_loses_its_kickoff(self):
        keys = [r["match_key"] for r in record()["rows"]]
        rows = [row(k, date=k.split("|")[0], kickoff=k.split("|")[0] + "T" + k.split("|")[1] + ":00Z")
                for k in keys]
        before = [r["date"] for r in rows]
        self.assertEqual(centre.apply_postponements(rows), len(keys))
        for rec, was in zip(rows, before):
            self.assertEqual(rec["status"], "postponed")
            self.assertIsNone(rec["kickoff_utc"], "a postponed fixture must not render a time it does not have")
            self.assertTrue(rec["match_key"], "the key is the identity and it is never dropped")
            self.assertEqual(rec["date"], was, "the date stays the originally scheduled day")
            self.assertEqual(rec["status_note"], "مؤجلة")
            self.assertTrue((rec.get("postponed_reason_ar") or "").strip())
            self.assertTrue((rec.get("postponed_source_label") or "").strip())

    def test_a_row_the_record_does_not_name_is_untouched(self):
        rec = row("2026-12-07|20:00|ys:1|ys:2")
        before = dict(rec)
        centre.apply_postponements([rec])
        self.assertEqual(rec, before)

    def test_applying_twice_changes_nothing_more(self):
        keys = [r["match_key"] for r in record()["rows"]]
        rows = [row(k) for k in keys]
        centre.apply_postponements(rows)
        once = json.dumps(rows, sort_keys=True, ensure_ascii=False)
        centre.apply_postponements(rows)
        self.assertEqual(json.dumps(rows, sort_keys=True, ensure_ascii=False), once)


if __name__ == "__main__":
    unittest.main()
