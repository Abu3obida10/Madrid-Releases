"""A row cannot receive a 404 for a page it never had an id for.

Owner 2026-12-19 (parent 13:39 EET): 2026-12-07|16:00|ys:6585|ys:78789 carries no fotmob_match_id and its
stats_absent said `http 404`. A page cannot answer 404 for a match with no id - the reason claimed a fetch that
could not happen, and it read as absence at the source when it is our own gap.
"""
import os
import unittest

SRC = open(os.path.join(os.path.dirname(__file__), '..', 'scripts', 'build_match_stats.py'),
           encoding='utf-8').read()


class TheReasonNeedsAnIdBehindIt(unittest.TestCase):
    def test_the_no_id_case_is_named_before_the_unreadable_state(self):
        self.assertIn("if not entry.get('fotmob_match_id'):", SRC)
        self.assertIn("move_state(entry, old, 'no_fotmob_id')", SRC)

    def test_the_reason_says_no_page_was_fetched(self):
        self.assertIn('so no page was fetched for', SRC)
        self.assertIn('and no 404 was ever received', SRC)


if __name__ == '__main__':
    unittest.main()
