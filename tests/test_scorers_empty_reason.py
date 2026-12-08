#!/usr/bin/env python3
"""An empty scorer list has to say why it is empty.

Owner 2026-12-08 (parent 16:44 EET): "٧٣ قايمة هدافين منشورة فاضية ومفيش ولا صف مكتوب عليه «مصدر ناقص». اعمل القاعدة
اللي اتفقنا عليها: القايمة الفاضية تتنشر بسببها المكتوب، مش فاضية وخلاص." On the served file at 14:42:27Z that is 73
empty lists: 43 carry a sentence, 30 say `parsed` with no score and no note. This counts the 30 and reports; it becomes
blocking in its own commit on the first cycle it reads zero.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, 'scripts', 'feed_gate'))

import validate_feeds as g  # noqa: E402


def res():
    return {"errors": [], "warnings": [], "metrics": {}, "sets": {}}


def run(rows):
    r = res()
    g.check_scorers_empty_reason(r, rows, {})
    return [e for e in r["errors"] if e["check"] == "scorers_empty_no_reason"]


class ScorersEmptyNeedsAReason(unittest.TestCase):
    def test_an_empty_list_with_nothing_beside_it_is_counted(self):
        errs = run([("k1", {"scorers": [], "scorers_state": "parsed"})])
        self.assertEqual(errs[0]["count"], 1)

    def test_a_note_is_the_reason(self):
        errs = run([("k1", {"scorers": [], "scorers_state": "needs_review",
                            "note": "the page lists 4 goals against a 2-3 score"})])
        self.assertEqual(errs, [])

    def test_not_parsed_says_out_loud_that_nobody_read_it(self):
        self.assertEqual(run([("k1", {"scorers": [], "scorers_state": "not_parsed"})]), [])

    def test_a_goalless_score_is_its_own_reason(self):
        self.assertEqual(run([("k1", {"scorers": [], "scorers_state": "parsed", "final_score": [0, 0]})]), [])

    def test_parsed_on_a_scoring_match_with_no_note_is_counted(self):
        # also caught by scorers_empty, but the reason is missing as well and this check says so
        self.assertEqual(len(run([("k1", {"scorers": [], "scorers_state": "parsed", "final_score": [2, 3]})])), 1)

    def test_a_non_empty_list_is_never_asked_for_a_reason(self):
        self.assertEqual(run([("k1", {"scorers": [{"player_name_ar": "x"}], "scorers_state": "parsed"})]), [])

    def test_it_reports_rather_than_blocks_until_the_count_reaches_zero(self):
        self.assertIn("scorers_empty_no_reason", g.REPORTING_CHECKS)
        self.assertFalse(g.is_blocking("scorers_empty_no_reason"))


if __name__ == '__main__':
    unittest.main()
