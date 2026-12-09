#!/usr/bin/env python3
"""A row that says "verified" has to name the page it was verified against.

Owner 2026-12-08 (parent 16:44 EET): "verified من غير verified_url = مرفوض في البوابة. القيمة اللي بتقول «متحقّق» من غير
صفحة اتقرأت مش متحقّقة." The field is a claim about a second read; without the url nothing on the file distinguishes
it from a value somebody marked by hand, and the two rows that reversed a Confederation Cup order were published on
exactly that kind of claim.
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
    g.check_score_provenance(r, rows, {})
    return [e for e in r["errors"] if e["check"] == "verified_without_page"]


class VerifiedWithoutPage(unittest.TestCase):
    def test_a_named_source_with_no_page_is_refused(self):
        errs = run([("k1", {"score": {"source": "filgoal", "verified_source": "365scores"}})])
        self.assertEqual(len(errs), 1)
        self.assertEqual(errs[0]["count"], 1)

    def test_a_truthy_verified_flag_with_no_page_is_refused(self):
        errs = run([("k1", {"score": {"source": "filgoal", "verified": True}})])
        self.assertEqual(errs[0]["count"], 1)

    def test_a_source_with_its_page_and_a_read_passes(self):
        errs = run([("k1", {"score": {"source": "filgoal", "verified_source": "365scores",
                                      "verified_url": "https://www.365scores.com/match/1",
                                      "reread_at": "2026-12-09T15:20:00Z"}})])
        self.assertEqual(errs, [])

    def test_a_source_with_its_page_and_no_read_is_refused(self):
        """Owner 2026-12-09 (parent, 17:33): a url that agrees with another url is a comparison, not a read.

        This is the row that passed the old test and was the hole: a builder comparing two urls writes verified_url
        and verified_source together, so the check that existed to catch it was satisfied by the comparison itself.
        """
        errs = run([("k1", {"score": {"source": "filgoal", "verified_source": "365scores",
                                      "verified_url": "https://www.365scores.com/match/1"}})])
        self.assertEqual(len(errs), 1)
        self.assertEqual(errs[0]["count"], 1)

    def test_a_read_on_a_source_entry_counts(self):
        errs = run([("k1", {"score": {"source": "filgoal", "verified_source": "365scores",
                                      "verified_url": "https://www.365scores.com/match/1"},
                           "sources": [{"site": "365scores", "reread_at": "2026-12-09T15:20:00Z"}]})])
        self.assertEqual(errs, [])

    def test_the_string_false_is_not_a_claim(self):
        errs = run([("k1", {"score": {"source": "filgoal", "verified": "false"}})])
        self.assertEqual(errs, [])

    def test_a_row_with_no_score_is_not_a_claim(self):
        self.assertEqual(run([("k1", {})]), [])
        self.assertEqual(run([("k1", {"score": None})]), [])

    def test_it_reports_until_the_deploy_and_then_stops_the_run(self):
        """Owner 2026-12-09 (parent, 17:40): reports until the 21:00Z deploy, then blocks in its own commit.

        Flipping this assertion back to assertTrue is the whole of that commit; the check itself does not change.
        """
        self.assertFalse(g.is_blocking("verified_without_page"))


if __name__ == '__main__':
    unittest.main()
