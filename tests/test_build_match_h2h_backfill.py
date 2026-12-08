"""The h2h backfill reads the whole queue in one run, not ten a cycle.

Owner 2026-12-08 (parent 16:53): ten fixtures a cycle against a queue of 260 is a drip, not a rate. Measured on the
source: 30 real pages, 30x HTTP 200, 0.48s mean, ~1s per fixture with the 0.5s gap, no 429 and no 403. These tests
hold the three things that make one run safe: the cap is a number the caller sets, the window reaches fixtures the
30-day floor could not see, and a time budget stops the step instead of leaving a read half-done.
"""
import os
import re
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, '..', 'scripts', 'build_match_h2h.py')


def source():
    with open(SRC, encoding='utf-8') as f:
        return f.read()


class BackfillContract(unittest.TestCase):
    def test_the_cap_is_a_caller_set_number_and_not_ten(self):
        s = source()
        self.assertIn("backfill_limit = 400", s)
        self.assertIn("'--backfill-limit'", s)
        self.assertIn('backfill[:backfill_limit]', s)
        # the old drip: a literal ten on both the print and the slice
        self.assertNotIn('min(len(backfill), 10)', s)
        self.assertNotIn('backfill[:10]', s)

    def test_the_window_is_wider_than_thirty_days(self):
        s = source()
        self.assertIn('backfill_days * 86400', s)
        self.assertIn("backfill_days = 400", s)

    def test_a_spent_budget_defers_a_fixture_instead_of_inventing_it(self):
        s = source()
        self.assertIn('backfill_deferred', s)
        self.assertIn('time.time() - t0 > backfill_seconds', s)
        # the deferral must skip the fixture, never write a row for it
        block = s[s.index('backfill_deferred'):]
        block = block[:block.index('continue') + len('continue')]
        self.assertNotIn("built[key]", block)

    def test_the_politeness_gap_is_kept(self):
        self.assertIn('time.sleep(0.5)', source())
