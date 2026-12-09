#!/usr/bin/env python3
"""An unread row with no measurement is counted beside the reasons, not as one of them.

`unread_reasons` published `reason_not_recorded: 55` beside two real codes, so 55 of 134 rows read as "the reader
looked and recorded no reason" when the truth is that the attempt record predates the field the code is read from.
A count that stands in for a measurement it does not have is the thing the number was supposed to expose.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import build_match_details_feed as feed  # noqa: E402


def row(code):
    return {"no_read_reason_code": code}


class TheUnmeasuredRowsAreNotAReason(unittest.TestCase):
    def test_the_legacy_token_is_counted_on_its_own(self):
        rows = {"a": row("no_page_for_fixture"), "b": row("page_found_for_other_fixture"),
                "c": row("reason_not_recorded"), "d": row("reason_not_recorded")}
        reasons, unmeasured = feed.unread_reason_counts(rows)
        self.assertEqual(reasons, {"no_page_for_fixture": 1, "page_found_for_other_fixture": 1})
        self.assertEqual(unmeasured, 2)

    def test_a_row_with_no_code_at_all_is_not_an_unread_row(self):
        reasons, unmeasured = feed.unread_reason_counts({"a": row(None), "b": {}})
        self.assertEqual((reasons, unmeasured), ({}, 0))

    def test_the_reasons_still_add_up_to_the_rows_they_describe(self):
        rows = {"a": row("no_page_for_fixture"), "b": row("no_page_for_fixture"),
                "c": row("reason_not_recorded")}
        reasons, unmeasured = feed.unread_reason_counts(rows)
        self.assertEqual(sum(reasons.values()) + unmeasured, 3)


if __name__ == "__main__":
    unittest.main()
