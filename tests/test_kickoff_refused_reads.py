#!/usr/bin/env python3
"""A refused reading keeps the time and is counted: the failure is recorded, it does not overwrite the success.

Owner 2026-12-09 (parent 13:25): "the field stays as it is, and another field counts the refused attempts - the
failure gets recorded, not written over the success". The keep-the-time half landed at 09:04 (`_not_announced`, with
`kickoff_conflict` beside the time). This holds the counting half: `kickoff_refused_reads.count` counts distinct
refused readings, so a rebuild that repeats the same refusal does not inflate it, and `recent` keeps the last three
so a repeat is visible. A withdrawn or postponed time is not a refusal: there the organiser took the time back, and
the time still clears.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import kickoff_policy as KP  # noqa: E402

SLOTS = {
    "الدوري الإسباني": {"utc": {"13:00", "15:15", "17:30", "20:00"}, "lo": None, "hi": None,
                        "days": "weekend", "evidence": {"source_url": "https://example.invalid/laliga"}},
}


def row(**kw):
    base = {"match_key": "2027-01-03|14:00|ys:8633|ys:8305", "date": "2027-01-03",
            "kickoff_utc": "2027-01-03T14:00:00Z", "competition_ar": "الدوري الإسباني",
            "home_team_id": 8633, "away_team_id": 8305, "status": "not_started",
            "canon": "2027-01-03T14:00:00|ys:8633|ys:8305"}
    base.update(kw)
    return base


class TheRefusalIsCounted(unittest.TestCase):
    def test_one_refused_reading_is_counted_once_and_the_time_stays(self):
        r = row()
        KP.apply([r], SLOTS, {})
        self.assertEqual(r["kickoff_refused_reads"]["count"], 1)
        self.assertEqual(r["kickoff_utc"], "2027-01-03T14:00:00Z")
        self.assertEqual(r["kickoff_conflict"]["kept_time_utc"], "2027-01-03T14:00:00Z")
        self.assertEqual(r["kickoff_refused_reads"]["recent"][0]["kept_time_utc"], "2027-01-03T14:00:00Z")

    def test_a_rebuild_that_repeats_the_same_refusal_does_not_inflate_the_count(self):
        # The count measures the source, not the build frequency: the same refused reading twice is one attempt.
        r = row()
        KP.apply([r], SLOTS, {})
        KP.apply([r], SLOTS, {})
        KP.apply([r], SLOTS, {})
        self.assertEqual(r["kickoff_refused_reads"]["count"], 1)
        self.assertEqual(len(r["kickoff_refused_reads"]["recent"]), 1)
        self.assertEqual(r["kickoff_utc"], "2027-01-03T14:00:00Z")

    def test_a_different_refused_reading_is_a_second_attempt(self):
        r = row()
        r["kickoff_refused_reads"] = {"count": 1, "recent": [
            {"why": "impossible_slot", "rejected_reading": "an earlier reading",
             "kept_time_utc": "2027-01-03T14:00:00Z"}]}
        KP.apply([r], SLOTS, {})
        self.assertEqual(r["kickoff_refused_reads"]["count"], 2)
        self.assertEqual(len(r["kickoff_refused_reads"]["recent"]), 2)
        self.assertEqual(r["kickoff_utc"], "2027-01-03T14:00:00Z")

    def test_only_the_last_three_readings_are_kept(self):
        r = row()
        for i in range(5):
            r["kickoff_refused_reads"] = {"count": i, "recent": [
                {"why": "impossible_slot", "rejected_reading": "reading %d" % j, "kept_time_utc": None}
                for j in range(i)]}
            KP.apply([r], SLOTS, {})
        self.assertEqual(len(r["kickoff_refused_reads"]["recent"]), 3)


class AWithdrawalIsNotARefusal(unittest.TestCase):
    def test_a_withdrawn_time_clears_and_is_not_counted(self):
        # The organiser took the time back: that is a different fact from us refusing a reading, and the time goes.
        rec = {"match_key": "2027-01-03|14:00|ys:8633|ys:8305", "date": "2027-01-03",
               "kickoff_utc": "2027-01-03T14:00:00Z"}
        KP._not_announced(rec, "المصدر شال الوقت", None, "withdrawn")
        self.assertIsNone(rec["kickoff_utc"])
        self.assertNotIn("kickoff_refused_reads", rec)


if __name__ == "__main__":
    unittest.main()
