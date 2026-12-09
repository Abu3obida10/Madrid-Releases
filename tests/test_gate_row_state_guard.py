#!/usr/bin/env python3
"""The row `state` field is a phase, and the guard asks whether any writer is out of vocabulary.

Owner 2026-12-09 (parent, 17:47): "غيّر اسمه، متشيلوش. الحارس ده بيسأل سؤال حقيقي — «فيه كاتب بيحط حالة صف مش في
المفردات؟» — والجواب صفر دلوقتي وممكن يبقى غير صفر بكرة لو حد كتب row['state'] = 'conflict' بالغلط. بس اسمه الحالي
بيقول «عدد صفوف التعارض» وهو بيعدّ حاجة تانية."

The 60 the publisher described as "60 rows with state: conflict" are 60 stats[].status entries over 40 rows. No writer
puts conflict in a row's state: build_match_stats.py writes phases (phase_state 89-105, move_state/move_row_state
106-131, out_of_window_state 695-711, direct writes 340, 763, 1421). This test pins the guard to that vocabulary so a
state nobody described is a finding, and pins the guard to reporting so it never stops a publish on its own.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, 'scripts', 'feed_gate'))

import validate_feeds as g  # noqa: E402


def res():
    return {"errors": [], "warnings": [], "metrics": {}, "sets": {}}


def run(states):
    r = res()
    rows = [("k%d" % i, {"state": st, "stats": []}) for i, st in enumerate(states)]
    g.check_match_stats(r, rows, {})
    return [e for e in r["errors"] if e["check"] == "guard_row_state_outside_vocabulary"]


class RowStateGuard(unittest.TestCase):
    def test_every_written_state_is_in_vocabulary(self):
        self.assertEqual(run(sorted(g.MATCH_STATS_ROW_STATES)), [])

    def test_a_conflict_row_state_is_a_finding(self):
        # the mistake the guard exists for: someone writes the stats-level word into the row-level field.
        errs = run(["finished", "conflict"])
        self.assertEqual(len(errs), 1)
        self.assertEqual(errs[0]["count"], 1)
        self.assertEqual(errs[0]["sample"], ["k1"])

    def test_a_row_with_no_state_is_a_finding(self):
        self.assertEqual(run([None])[0]["count"], 1)

    def test_the_guard_reports_and_never_stops_the_run(self):
        self.assertFalse(g.is_blocking("guard_row_state_outside_vocabulary"))

    def test_the_misleading_counter_name_is_gone(self):
        r = res()
        g.check_match_stats(r, [("k", {"state": "finished", "stats": []})], {})
        self.assertNotIn("stats_state_conflict_rows", r["metrics"])
        self.assertIn("stats_field_conflict_rows", r["metrics"])


if __name__ == "__main__":
    unittest.main()
