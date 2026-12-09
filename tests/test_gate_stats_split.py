"""The empty-stats counter is split by why the row is empty, because one ratio hid the half that matters.

Owner 2026-12-09 (parent, 17:04): "افصل الاتنين في البوابة. ٢٣ ما اتلعبتش != ٨٨ ما قريناهاش. نسبة واحدة تجمعهم بتخفي
الـ٨٨. والـ٤٣ بتوع FotMob دول رقم يستاهل يظهر لوحده."

Measured on the served match_stats.json at 2026-12-09 15:10Z: 112 rows with an empty stats[] - 23 not played yet
(not_started 22, not_played 1), 89 the builder says it did not read (not_read 40, fotmob_unreadable 34, no_fotmob_id
9, no_stats_on_page 5, outside_read_window 1), and 43 of those waiting on FotMob (fotmob_unreadable + no_fotmob_id).
89 + 23 = 112.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts', 'feed_gate'))
import validate_feeds as V  # noqa: E402


def res():
    return {"metrics": {}, "errors": [], "warnings": [], "reports": []}


def row(state, stats=None):
    return {"state": state, "stats": stats if stats is not None else []}


class TheEmptyStatsCounterIsSplit(unittest.TestCase):

    def counts(self, rows):
        r = res()
        V.check_match_stats(r, [("k%d" % i, x) for i, x in enumerate(rows)], {})
        return {k: v["count"] for k, v in r["metrics"].items() if k.startswith(("empty_stats", "stats_waiting"))}

    def test_the_unplayed_rows_are_not_counted_as_unread(self):
        c = self.counts([row("not_started"), row("not_played"), row("not_read")])
        self.assertEqual(c["empty_stats_unplayed"], 2)
        self.assertEqual(c["empty_stats_not_read"], 1)
        self.assertEqual(c["empty_stats_section"], 3)

    def test_the_fotmob_waiting_rows_are_their_own_number(self):
        c = self.counts([row("fotmob_unreadable"), row("no_fotmob_id"), row("not_read")])
        self.assertEqual(c["stats_waiting_fotmob"], 2)
        self.assertEqual(c["empty_stats_not_read"], 3)

    def test_a_row_that_has_stats_is_in_none_of_them(self):
        c = self.counts([row("not_read", stats=[{"key": "possession"}]), row("not_started")])
        self.assertEqual(c["empty_stats_section"], 1)
        self.assertEqual(c["empty_stats_not_read"], 0)
        self.assertEqual(c["empty_stats_unplayed"], 1)
        self.assertEqual(c["stats_waiting_fotmob"], 0)

    def test_the_three_states_lists_are_the_builders_own_words(self):
        # A state the builder invents tomorrow is not silently counted as unread: it lands in the total only, which
        # is the third state this file keeps insisting on - not matched, not failed, not counted.
        c = self.counts([row("a_state_nobody_listed")])
        self.assertEqual(c["empty_stats_section"], 1)
        self.assertEqual(c["empty_stats_not_read"], 0)
        self.assertEqual(c["empty_stats_unplayed"], 0)


if __name__ == '__main__':
    unittest.main()
