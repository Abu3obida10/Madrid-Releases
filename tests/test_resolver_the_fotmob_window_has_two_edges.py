#!/usr/bin/env python3
"""The backfill window has two edges, and both of them are the days the owner named.

Owner 2026-12-11 (parent): one pass over 2026-11-29 to 2026-12-10, and no widening beyond it. 2026-11-29 is the
start because 26 finished documents sit on that day and were on the screen; a day before it is not in this pass,
and a day after the end is not either. The flag stays off for the scheduled run, so the only thing that can open
the window is a command that asks for it.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import resolve_365_fixtures as resolver  # noqa: E402


def a_fixture(day):
    return {'match_key': '%s|17:00|ys:1|ys:2' % day}


class BothEdgesAreInclusiveAndNothingPastThem(unittest.TestCase):
    def test_the_first_day_is_inside(self):
        self.assertTrue(resolver.in_backfill_window(a_fixture('2026-11-29')))

    def test_the_day_before_it_is_outside(self):
        self.assertFalse(resolver.in_backfill_window(a_fixture('2026-11-28')))

    def test_the_last_day_is_inside(self):
        self.assertTrue(resolver.in_backfill_window(a_fixture('2026-12-10')))

    def test_the_day_after_it_is_outside(self):
        self.assertFalse(resolver.in_backfill_window(a_fixture('2026-12-11')))

    def test_the_window_is_the_two_days_the_owner_named(self):
        self.assertEqual(resolver.FOTMOB_BACKFILL_WINDOW, ('2026-11-29', '2026-12-10'))

    def test_a_fixture_with_no_readable_day_is_outside(self):
        self.assertFalse(resolver.in_backfill_window({'match_key': ''}))
        self.assertFalse(resolver.in_backfill_window(None))


if __name__ == '__main__':
    unittest.main()
