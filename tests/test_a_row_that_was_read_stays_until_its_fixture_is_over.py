#!/usr/bin/env python3
"""A row that was read stays in the file until its own fixture is over - it does not vanish because it was fixed.

Owner 2026-12-18 (parent 08:26 EET). The nine rows under `rows:failed` in `data/row_page_reads.json` left the file
twice in one night, for opposite reasons, and the content guard refused both:

  * run 50220890995 wrote `failed: []` because ysscores answered 500 site-wide and nothing was attempted - the fix
    for that is `not_retried_this_cycle`;
  * run 50236145431 wrote `failed: []` because all nine pages answered (`read 9 of 9 · failed 0`) and
    `carry_failed_forward` removed them, as it was told to.

Both are "a row stopped being mentioned", and a reader cannot tell a fixed row from a lost one. So a page that
answers turns its row into `state: read_ok` with `read_ok_at_utc`, and the row leaves only when its own kickoff is
more than a day behind - the rule `data/quarantine.json` uses, which is why the guard's window list now carries this
file too.
"""
import datetime as dt
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import read_row_pages as R  # noqa: E402

NOW = dt.datetime(2026, 12, 18, 6, 10, 0)
FAILED = [{'match_key': '2026-12-18|13:00|ys:550433|ys:1787233', 'source_url': 'u1', 'error': 'HTTP Error 500',
           'read_at_utc': '2026-12-18T03:48:38Z', 'state': 'failed'},
          {'match_key': '2026-12-18|16:00|ys:517894|ys:102769', 'source_url': 'u2', 'error': 'HTTP Error 500',
           'read_at_utc': '2026-12-18T03:48:38Z', 'state': 'failed'}]


class ARowThatWasReadStays(unittest.TestCase):
    def test_a_page_that_answered_keeps_its_row_marked_read_ok(self):
        out = R.carry_failed_forward(FAILED, {'2026-12-18|13:00|ys:550433|ys:1787233'},
                                     [], read_keys={'2026-12-18|13:00|ys:550433|ys:1787233'}, now=NOW)
        self.assertEqual(len(out), 2, 'the row left the file instead of being marked')
        row = [r for r in out if r['match_key'].startswith('2026-12-18|13:00')][0]
        self.assertEqual(row['state'], 'read_ok')
        self.assertEqual(row['read_ok_at_utc'], '2026-12-18T06:10:00Z')
        self.assertEqual(row['error'], 'HTTP Error 500', 'the reason it failed is the record and must survive')

    def test_a_row_nobody_tried_still_says_so(self):
        out = R.carry_failed_forward(FAILED, set(), [], read_keys=set(), now=NOW)
        self.assertEqual(len(out), 2)
        for row in out:
            self.assertIs(row['not_retried_this_cycle'], True)

    def test_a_read_row_leaves_once_its_fixture_is_a_day_behind(self):
        old = [{'match_key': '2026-12-16|13:00|ys:1|ys:2', 'state': 'read_ok',
                'read_ok_at_utc': '2026-12-16T14:00:00Z'}]
        self.assertEqual(R.carry_failed_forward(old, set(), [], read_keys=set(), now=NOW), [])

    def test_a_read_row_inside_its_day_stays(self):
        recent = [{'match_key': '2026-12-18|13:00|ys:1|ys:2', 'state': 'read_ok',
                   'read_ok_at_utc': '2026-12-18T05:00:00Z'}]
        self.assertEqual(len(R.carry_failed_forward(recent, set(), [], read_keys=set(), now=NOW)), 1)

    def test_the_guard_allows_that_row_to_leave_by_the_window(self):
        import guard_content_not_lost as G
        self.assertIn('row_page_reads.json', G.WINDOW_SCOPED)


if __name__ == '__main__':
    unittest.main()
