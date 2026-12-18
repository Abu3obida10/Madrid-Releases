#!/usr/bin/env python3
"""A goal that was published and is not published any more leaves a written record of leaving.

Owner 2026-12-18 (parent 17:26 Cairo): `2026-12-17|20:00|ys:10200|ys:10204` carried two goals at
`2026-12-18T14:05:45Z` (62' home, 32' away) and one at `15:20:06Z`, and the only trace was
`goals_not_goals_removed` moving 1 -> 2. A row that loses a goal in silence is worse than a row that says it is not
sure: the reader cannot tell a correction from a bug, and the next cycle has nothing to compare against.

The record says what left and where it was last published. It does not decide whether the goal was wrong to leave.
"""
import importlib.util
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'scripts'))
SPEC = importlib.util.spec_from_file_location(
    'centre', os.path.join(HERE, '..', 'scripts', 'build_match_center.py'))
C = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(C)

KEY = '2026-12-17|20:00|ys:10200|ys:10204'


def _goal(minute, player, type_='goal'):
    return {'player': player, 'minute': minute, 'type': type_, 'state': 'live_ticks_365'}


def _row(home, away, score=(1, 1)):
    return {'match_key': KEY, 'score_home': score[0], 'score_away': score[1],
            'scorers': {'home': list(home), 'away': list(away)}}


class AGoalThatLeaves(unittest.TestCase):
    def test_a_goal_that_is_gone_is_recorded_with_what_left(self):
        prev = {'generated_utc': '2026-12-18T14:05:45Z',
                'matches': [_row([_goal(62, 'فاكوندو بيليستري')], [_goal(32, 'تشارالامبوس كوستولاس')])]}
        doc = {'generated_utc': '2026-12-18T15:20:06Z',
               'matches': [_row([_goal(62, 'فاكوندو بيليستري')], [], score=(1, 0))]}
        out = C.note_the_goals_that_left_the_list(doc, prev)
        self.assertEqual(out, {'rows': 1, 'goals': 1})
        rec = doc['matches'][0]['goals_removed_since_previous'][0]
        self.assertEqual(rec['side'], 'away')
        self.assertEqual(rec['minute'], 32)
        self.assertEqual(rec['player'], 'تشارالامبوس كوستولاس')
        self.assertEqual(rec['seen_in'], '2026-12-18T14:05:45Z', 'the stamp of the file it was published in')
        self.assertEqual(rec['score_before'], '1-1')
        self.assertEqual(rec['score_now'], '1-0')
        self.assertTrue(rec['removed_at'])

    def test_a_row_that_kept_its_goals_says_nothing(self):
        prev = {'generated_utc': 'a', 'matches': [_row([_goal(62, 'x')], [_goal(32, 'y')])]}
        doc = {'generated_utc': 'b', 'matches': [_row([_goal(62, 'x')], [_goal(32, 'y')])]}
        self.assertEqual(C.note_the_goals_that_left_the_list(doc, prev), {'rows': 0, 'goals': 0})
        self.assertNotIn('goals_removed_since_previous', doc['matches'][0])

    def test_a_goal_that_is_added_is_not_a_goal_that_left(self):
        prev = {'generated_utc': 'a', 'matches': [_row([_goal(62, 'x')], [])]}
        doc = {'generated_utc': 'b', 'matches': [_row([_goal(62, 'x')], [_goal(71, 'z')])]}
        self.assertEqual(C.note_the_goals_that_left_the_list(doc, prev), {'rows': 0, 'goals': 0})

    def test_a_row_that_is_new_this_cycle_has_nothing_to_compare_against(self):
        prev = {'generated_utc': 'a', 'matches': []}
        doc = {'generated_utc': 'b', 'matches': [_row([_goal(62, 'x')], [])]}
        self.assertEqual(C.note_the_goals_that_left_the_list(doc, prev), {'rows': 0, 'goals': 0})

    def test_the_record_names_the_type_the_goal_carried(self):
        prev = {'generated_utc': 'a', 'matches': [_row([], [_goal(83, 'ياسين العياري', 'disallowed')])]}
        doc = {'generated_utc': 'b', 'matches': [_row([], [])]}
        C.note_the_goals_that_left_the_list(doc, prev)
        self.assertEqual(doc['matches'][0]['goals_removed_since_previous'][0]['was_type'], 'disallowed')


if __name__ == '__main__':
    unittest.main()
