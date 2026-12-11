#!/usr/bin/env python3
"""The build reads the fixtures near kickoff first, and a fixture it does not read says why.

Measured 2026-12-12: 674 `not_started` documents against a 900-second read budget, 29 of them with venue, h2h and
form all empty and all `not_probed`. Preston x Middlesbrough, eleven hours from kickoff with a verified FotMob id on
disk, was one of them. `not_probed` reads like a promise nobody kept; the row now says whether the fixture is outside
the window this build reads or the budget ran out before it.
"""
import os
import sys
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_match_details_feed as F  # noqa: E402


def rec(hours_from_now, key):
    return {'match_key': key,
            'kickoff_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(time.time() + hours_from_now * 3600))}


class TheReadWindow(unittest.TestCase):
    def test_a_fixture_eleven_hours_out_is_inside(self):
        self.assertTrue(F.in_read_window(rec(11, 'a')))

    def test_a_fixture_four_days_out_is_outside(self):
        self.assertFalse(F.in_read_window(rec(96, 'b')))

    def test_a_fixture_two_days_behind_is_outside(self):
        self.assertFalse(F.in_read_window(rec(-48, 'c')))

    def test_a_fixture_with_no_kickoff_is_outside(self):
        self.assertFalse(F.in_read_window({'match_key': 'd', 'kickoff_utc': ''}))


class TheQueueOrder(unittest.TestCase):
    def test_the_nearest_kickoff_is_read_first(self):
        rows = [rec(60, 'far'), rec(3, 'near'), rec(20, 'middle')]
        self.assertEqual([r['match_key'] for r in F.read_order(rows)], ['near', 'middle', 'far'])

    def test_a_fixture_outside_the_window_goes_after_every_one_inside(self):
        rows = [rec(200, 'outside'), rec(60, 'inside')]
        self.assertEqual([r['match_key'] for r in F.read_order(rows)], ['inside', 'outside'])


class TheReasonSaysWhich(unittest.TestCase):
    def test_an_unread_fixture_keeps_the_reason_it_was_given(self):
        self.assertEqual(F.absent_reason(False, True, False, 'outside_read_window'), 'outside_read_window')
        self.assertEqual(F.absent_reason(False, True, False, 'read_budget_exhausted'), 'read_budget_exhausted')

    def test_a_read_field_still_answers_for_itself(self):
        self.assertEqual(F.absent_reason(True, True, False, 'outside_read_window'), 'probed_empty')

    def test_the_default_is_unchanged_for_every_other_caller(self):
        self.assertEqual(F.absent_reason(False, True, False), 'not_probed')


if __name__ == '__main__':
    unittest.main()
