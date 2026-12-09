#!/usr/bin/env python3
"""One competition is one cid, and its second spelling is a second row on the screen.

Owner 2026-12-09 (parent, 19:42): "cid ليه أكتر من اسم - مستهدف صفر ... وخليك عايز الرقمين في health.json، مش واحد.
والفرق بين الرقمين هو نفسه اللي بيقول إن الديدوب بيشتغل." So the metric counts cids, not entries: two names for one
cid is one finding, and an entry that declares itself an alias is not a second name - the app matches standings by
name, so the alias is the thing that keeps a second spelling out of the drawing.

The same message: "unreachable على ١٦ بطولة ده رقم محتاج سبب، مش حالة ... لازم يبان في health.json بأسمائهم - مش
يتجمّعوا في عدّاد واحد." So the unreachable entries are named one line each, never summed into a count alone.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, 'scripts', 'feed_gate'))

import validate_feeds as g  # noqa: E402


def run(rows):
    r = {"errors": [], "warnings": [], "metrics": {}, "sets": {}, "reports": []}
    g.check_standings(r, rows, {})
    return r


def metric(r):
    return r["metrics"]["standings_cid_multiple_names"]


def row(name, cid=None, **extra):
    comp = {"competition_id": cid, "tables": []}
    comp.update(extra)
    return (name, comp)


class OneCidOneName(unittest.TestCase):

    def test_two_names_for_one_cid_is_one_finding(self):
        m = metric(run([row("الدوري المصري", 552), row("دوري ORA", 552)]))
        self.assertEqual(m["count"], 1)
        self.assertEqual(m["rows"], ["552"])

    def test_the_denominator_is_cids_not_entries(self):
        m = metric(run([row("الدوري المصري", 552), row("دوري ORA", 552), row("الدوري السعودي", 649)]))
        self.assertEqual(m["total"], 2)

    def test_a_declared_alias_is_not_a_second_name(self):
        m = metric(run([row("الدوري المصري", 552), row("دوري ORA", 552, status="alias")]))
        self.assertEqual(m["count"], 0)

    def test_an_entry_pointing_at_another_is_not_a_second_name(self):
        m = metric(run([row("الدوري المصري", 552), row("دوري ORA", 552, duplicate_of="الدوري المصري")]))
        self.assertEqual(m["count"], 0)

    def test_a_name_with_no_cid_is_not_counted_here(self):
        # the name-only entries are their own finding (no id at all), not a second name for a cid.
        m = metric(run([row("مباراة ودية"), row("مباراة ودية ودية")]))
        self.assertEqual(m["count"], 0)
        self.assertEqual(m["total"], 0)

    def test_one_name_per_cid_reads_zero(self):
        m = metric(run([row("الدوري المصري", 552), row("الدوري السعودي", 649)]))
        self.assertEqual(m["count"], 0)
        self.assertEqual(m["total"], 2)


class UnreachableIsNamed(unittest.TestCase):

    def test_each_unreachable_competition_is_written_out(self):
        r = run([row("كأس قطر", status="unreachable", reason="no verified 365 id yet"),
                 row("كأس السوبر العراقي", status="unreachable", reason="no verified 365 id yet")])
        named = [x for x in r["reports"] if x["check"] == "standings_unreachable_named"]
        self.assertEqual(len(named), 1)
        self.assertIn("كأس قطر", named[0]["detail"])
        self.assertIn("كأس السوبر العراقي", named[0]["detail"])
        self.assertIn("no verified 365 id yet", named[0]["detail"])

    def test_nothing_unreachable_writes_no_report(self):
        r = run([row("الدوري المصري", 552)])
        self.assertEqual([x for x in r["reports"] if x["check"] == "standings_unreachable_named"], [])


if __name__ == "__main__":
    unittest.main()
