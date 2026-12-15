"""A name is copied from match_center only when the side and the minute agree.

Run from the repository root:  python3 scripts/tests/test_goal_name_sources.py
or:                            python3 -m unittest scripts.tests.test_goal_name_sources
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

import goal_name_sources as G  # noqa: E402

KEY = '2026-12-12|14:30|ys:1|ys:2'


def lane(*events):
    return {'matches': {KEY: {'events': list(events)}}}


def centre(scorers, key=KEY):
    return {'matches': [{'match_key': key, 'scorers': scorers}]}


def goal(minute, team='home', **extra):
    e = {'type': 'goal', 'minute': minute, 'team': team}
    e.update(extra)
    return e


def scorer(name, minute, **extra):
    s = {'player': name, 'minute': minute, 'type': 'goal'}
    s.update(extra)
    return s


class StrictMatchTest(unittest.TestCase):

    def test_same_side_same_minute_is_filled(self):
        doc = lane(goal(56, 'home'))
        n = G.fill_from_match_centre(doc, centre({'home': [scorer('محمد صلاح', 56)]}))
        e = doc['matches'][KEY]['events'][0]
        self.assertEqual(1, n)
        self.assertEqual('محمد صلاح', e['player'])
        self.assertEqual('محمد صلاح', e['player_name'])
        self.assertEqual('match_center', e['name_source'])
        self.assertEqual('resolved', e['name_state'])

    def test_three_minutes_is_inside_the_tolerance(self):
        doc = lane(goal(59, 'away'))
        n = G.fill_from_match_centre(doc, centre({'away': [scorer('اسم', 56)]}))
        self.assertEqual(1, n)

    def test_four_minutes_is_refused(self):
        doc = lane(goal(60, 'away'))
        n = G.fill_from_match_centre(doc, centre({'away': [scorer('اسم', 56)]}))
        self.assertEqual(0, n)
        self.assertNotIn('player', doc['matches'][KEY]['events'][0])

    def test_the_wrong_side_is_refused(self):
        doc = lane(goal(56, 'home'))
        n = G.fill_from_match_centre(doc, centre({'away': [scorer('اسم', 56)]}))
        self.assertEqual(0, n)

    def test_two_candidates_in_the_window_are_refused(self):
        doc = lane(goal(56, 'home'))
        n = G.fill_from_match_centre(doc, centre({'home': [scorer('أ', 55), scorer('ب', 57)]}))
        self.assertEqual(0, n)

    def test_order_alone_never_names_a_goal(self):
        # The three guesses the measurement refused: same side and same count, minutes 16/35/39 apart.
        doc = lane(goal(56, 'home'), goal(78, 'home'))
        n = G.fill_from_match_centre(doc, centre({'home': [scorer('أ', 40), scorer('ب', 43)]}))
        self.assertEqual(0, n)

    def test_one_scorer_names_one_goal(self):
        doc = lane(goal(56, 'home'), goal(57, 'home'))
        n = G.fill_from_match_centre(doc, centre({'home': [scorer('اسم', 56)]}))
        self.assertEqual(1, n)
        self.assertEqual('اسم', doc['matches'][KEY]['events'][0]['player'])
        self.assertNotIn('player', doc['matches'][KEY]['events'][1])

    def test_an_already_named_goal_is_never_replaced(self):
        doc = lane(goal(56, 'home', player='الاسم القديم', player_name='الاسم القديم'))
        n = G.fill_from_match_centre(doc, centre({'home': [scorer('اسم جديد', 56)]}))
        self.assertEqual(0, n)
        self.assertEqual('الاسم القديم', doc['matches'][KEY]['events'][0]['player'])

    def test_the_arabic_rule_is_applied(self):
        seen = []

        def arabic(name):
            seen.append(name)
            return 'من الخريطة'

        doc = lane(goal(56, 'home'))
        G.fill_from_match_centre(doc, centre({'home': [scorer('Salah', 56)]}), arabic=arabic)
        self.assertEqual(['Salah'], seen)
        self.assertEqual('من الخريطة', doc['matches'][KEY]['events'][0]['player'])

    def test_a_rule_that_returns_nothing_keeps_the_name(self):
        doc = lane(goal(56, 'home'))
        G.fill_from_match_centre(doc, centre({'home': [scorer('Salah', 56)]}), arabic=lambda n: None)
        self.assertEqual('Salah', doc['matches'][KEY]['events'][0]['player'])

    def test_a_rule_that_raises_keeps_the_name(self):
        def boom(name):
            raise RuntimeError('map missing')

        doc = lane(goal(56, 'home'))
        G.fill_from_match_centre(doc, centre({'home': [scorer('Salah', 56)]}), arabic=boom)
        self.assertEqual('Salah', doc['matches'][KEY]['events'][0]['player'])

    def test_the_reason_is_cleared_when_the_name_arrives(self):
        doc = lane(goal(56, 'home', name_missing_reason='reason_not_recorded'))
        G.fill_from_match_centre(doc, centre({'home': [scorer('اسم', 56)]}))
        self.assertNotIn('name_missing_reason', doc['matches'][KEY]['events'][0])

    def test_the_assist_rides_along_when_the_centre_has_one(self):
        doc = lane(goal(56, 'home'))
        G.fill_from_match_centre(doc, centre({'home': [scorer('اسم', 56, assist='صانع')]}))
        self.assertEqual('صانع', doc['matches'][KEY]['events'][0]['assist_name'])

    def test_no_centre_row_changes_nothing(self):
        doc = lane(goal(56, 'home'))
        self.assertEqual(0, G.fill_from_match_centre(doc, centre({}, key='2026-12-12|14:30|ys:9|ys:8')))
        self.assertEqual(0, G.fill_from_match_centre(doc, {}))

    def test_the_row_is_found_by_its_two_ids_when_the_key_shape_differs(self):
        doc = lane(goal(56, 'home'))
        other = {'matches': [{'match_key': 'postponed|ys:1|ys:2', 'scorers': {'home': [scorer('اسم', 56)]}}]}
        self.assertEqual(1, G.fill_from_match_centre(doc, other))

    def test_a_goal_with_no_minute_is_left_alone(self):
        doc = lane({'type': 'goal', 'team': 'home'})
        self.assertEqual(0, G.fill_from_match_centre(doc, centre({'home': [scorer('اسم', 56)]})))

    def test_other_event_types_are_left_alone(self):
        doc = lane({'type': 'yellow_card', 'minute': 56, 'team': 'home'})
        self.assertEqual(0, G.fill_from_match_centre(doc, centre({'home': [scorer('اسم', 56)]})))


if __name__ == '__main__':
    unittest.main(verbosity=2)
