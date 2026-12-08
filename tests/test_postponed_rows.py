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

    def test_the_record_and_the_centre_name_the_same_postponements(self):
        # Owner 2026-12-08 (parent): this asserted the literal count 9 and went red when a real, sourced
        # postponement was recorded (Orlando Pirates, a3928eea) - the record was missing the evidence, not the
        # other way round. A number that has to be edited every time a fixture is postponed is a test that is
        # wrong again by Friday. The invariant is the thing worth holding:
        #   * a row the centre publishes as postponed is named in the record, so something says why it is;
        #   * a row the record names is never published as anything else, so a recorded postponement cannot
        #     quietly come back as an upcoming fixture.
        # A record row whose fixture the feed has dropped entirely is not a published lie, so it is not failed
        # here; the guard's job is what the app serves, not what the record remembers.
        centre = json.load(open(os.path.join(ROOT, "match_center.json"), encoding="utf-8"))
        published = {m["match_key"]: m.get("status") for m in centre["matches"]}
        recorded = {r["match_key"] for r in record()["rows"]}
        postponed = {k for k, status in published.items() if status == "postponed"}
        self.assertEqual(sorted(postponed - recorded), [],
                         "the centre publishes a postponed row that the record does not name: nothing says why")
        self.assertEqual(sorted(k for k in recorded if k in published and published[k] != "postponed"), [],
                         "the record names a fixture the centre still publishes as an upcoming match")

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
            # 2026-12-07 (owner): this line used to assert the note was the word مؤجلة. The note now says why and
            # who said so, and the label is what the status already prints - the test moves with the behaviour.
            self.assertNotEqual((rec["status_note"] or "").strip(), "مؤجلة")
            self.assertIn((rec.get("postponed_reason_ar") or "").strip(), rec["status_note"])
            self.assertIn((rec.get("postponed_source_label") or "").strip(), rec["status_note"])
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

class Note(unittest.TestCase):
    """The note says why and who said so; the label is not a reason. Owner 2026-12-07."""

    def test_the_note_is_the_reason_and_the_source(self):
        recs = [row(r["match_key"]) for r in record()["rows"]]
        centre.apply_postponements(recs)
        for rec, entry in zip(recs, record()["rows"]):
            self.assertEqual(rec["status"], "postponed")
            self.assertIn(entry["reason_ar"], rec["status_note"])
            self.assertIn(entry["source_label"], rec["status_note"])
            self.assertNotEqual(rec["status_note"].strip(), "مؤجلة")

    def test_no_note_is_the_label_alone(self):
        recs = [row(r["match_key"]) for r in record()["rows"]]
        centre.apply_postponements(recs)
        self.assertEqual([r["match_key"] for r in recs if (r.get("status_note") or "").strip() == "مؤجلة"], [])


class Support(unittest.TestCase):
    """postponed requires a reason from a named source; without one the status is null. Owner 2026-12-07."""

    def test_a_postponement_with_no_reason_and_source_is_refused(self):
        rec = row("postponed|ys:1|ys:2", status="postponed")
        rec["status_note"] = None
        n = centre.enforce_postponed_support([rec])
        self.assertEqual(n, 1)
        self.assertIsNone(rec["status"])
        self.assertTrue(rec.get("postponed_unsupported"))
        self.assertTrue((rec.get("status_note") or "").strip())
        self.assertNotEqual((rec.get("status_note") or "").strip(), "مؤجلة")
        self.assertEqual(rec["match_key"], "postponed|ys:1|ys:2", "the row keeps its key")

    def test_a_channel_seeded_row_says_what_it_actually_is(self):
        rec = row("postponed|ys:3|ys:4", status="postponed")
        rec["state"] = "seeded_from_channel"
        centre.enforce_postponed_support([rec])
        self.assertIsNone(rec["status"])
        self.assertIn("صف قناة", rec["status_note"])

    def test_a_supported_postponement_is_left_alone(self):
        rec = row("postponed|ys:5|ys:6", status="postponed")
        rec["postponed_reason_ar"] = "تأجيل بقرار الاتحاد"
        rec["postponed_source_label"] = "المصدر الرسمي"
        n = centre.enforce_postponed_support([rec])
        self.assertEqual(n, 0)
        self.assertEqual(rec["status"], "postponed")
        self.assertFalse(rec.get("postponed_unsupported"))

    def test_a_reason_without_a_named_source_is_not_enough(self):
        rec = row("postponed|ys:7|ys:8", status="postponed")
        rec["postponed_reason_ar"] = "تأجيل"
        n = centre.enforce_postponed_support([rec])
        self.assertEqual(n, 1)
        self.assertIsNone(rec["status"])

    def test_a_row_that_is_not_postponed_is_never_touched(self):
        rec = row("2026-12-07|17:00|ys:9|ys:10", status="not_started")
        self.assertEqual(centre.enforce_postponed_support([rec]), 0)
        self.assertEqual(rec["status"], "not_started")

