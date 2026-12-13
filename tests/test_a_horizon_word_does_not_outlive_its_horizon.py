#!/usr/bin/env python3
"""`beyond_source_horizon` is derived from the kickoff, so it may not be inherited once the kickoff is inside.

2026-12-13: 25 rows on the 18:41 build carried the word with a kickoff 144 to 167 hours out, inside the 7-day
horizon the build already uses. The word was written when the fixture was outside and nothing took it back, so a
derived state could only move one way - the defect `announced` had on 2026-12-10.
"""
import importlib.util
import os
import sys
import unittest
import datetime as dt

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

_spec = importlib.util.spec_from_file_location('build_match_center', os.path.join(ROOT, 'scripts',
                                                                                 'build_match_center.py'))
B = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(B)


def kickoff_in(hours):
    return (dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=hours)).strftime('%Y-%m-%dT%H:%M:%SZ')


def row(state, hours):
    return {'match_key': 'k', 'status': 'not_started', 'kickoff_utc': kickoff_in(hours),
            'commentator_state': state, 'commentator_ar': None}


class TheHorizonWord(unittest.TestCase):
    def test_a_row_inside_the_horizon_leaves_the_horizon_word(self):
        rec = row('beyond_source_horizon', 144)
        B.apply_channels(rec, {'commentator_state': 'not_announced_yet'})
        self.assertEqual(rec['commentator_state'], 'not_announced_yet')
        self.assertTrue(rec.get('commentator_state_was_outside_horizon'))

    def test_a_row_inside_the_horizon_keeps_a_listed_answer(self):
        rec = row('beyond_source_horizon', 150)
        B.apply_channels(rec, {'commentator_state': 'not_listed'})
        self.assertEqual(rec['commentator_state'], 'not_listed')

    def test_a_row_outside_the_horizon_carries_the_word(self):
        rec = row('not_announced_yet', 200)
        B.apply_channels(rec, {'commentator_state': 'not_announced_yet'})
        self.assertEqual(rec['commentator_state'], 'beyond_source_horizon')

    def test_the_boundary_is_the_rule_the_file_names(self):
        self.assertEqual(B.COMMENTATOR_HORIZON_DAYS, 7)
        self.assertTrue(B._outside_commentator_horizon(row('not_announced_yet', 169)))
        self.assertFalse(B._outside_commentator_horizon(row('not_announced_yet', 167)))


if __name__ == '__main__':
    unittest.main()
