#!/usr/bin/env python3
"""A finished row's events are withheld when they do not add up to the centre's score."""
import importlib.util
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'scripts'))
_spec = importlib.util.spec_from_file_location(
    'bme', os.path.join(HERE, '..', 'scripts', 'build_match_events.py'))
bme = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bme)


def _m(sh, sa, status='finished'):
    return {'match_key': 'k', 'status': status, 'score_home': sh, 'score_away': sa}


def _row(n, kind='goal'):
    return {'events': [{'type': kind} for _ in range(n)]}


class Withholding(unittest.TestCase):

    def test_a_long_list_is_withheld_with_both_numbers(self):
        row = _row(4)
        rec = bme.withhold_events_that_disagree(_m(2, 0), row)
        self.assertEqual(row['events'], [])
        self.assertEqual(row['events_withheld']['events_total'], 4)
        self.assertEqual(row['events_withheld']['score_total'], 2)
        self.assertEqual(rec['match_key'], 'k')

    def test_a_short_list_is_withheld_too(self):
        row = _row(1)
        self.assertIsNotNone(bme.withhold_events_that_disagree(_m(2, 1), row))
        self.assertEqual(row['events'], [])

    def test_a_list_that_adds_up_is_left_alone(self):
        row = _row(3)
        self.assertIsNone(bme.withhold_events_that_disagree(_m(2, 1), row))
        self.assertEqual(len(row['events']), 3)
        self.assertNotIn('events_withheld', row)

    def test_a_row_that_is_not_finished_is_left_alone(self):
        row = _row(4)
        self.assertIsNone(bme.withhold_events_that_disagree(_m(2, 0, status='live'), row))
        self.assertEqual(len(row['events']), 4)

    def test_non_goal_events_do_not_count(self):
        row = {'events': [{'type': 'goal'}, {'type': 'card'}, {'type': 'substitution'}]}
        self.assertIsNone(bme.withhold_events_that_disagree(_m(1, 0), row))

    def test_an_empty_list_is_not_a_disagreement(self):
        row = {'events': []}
        self.assertIsNone(bme.withhold_events_that_disagree(_m(2, 0), row))

    def test_a_row_with_no_score_is_left_alone(self):
        row = _row(2)
        self.assertIsNone(bme.withhold_events_that_disagree({'match_key': 'k', 'status': 'finished',
                                                            'score_home': None, 'score_away': 0}, row))
        self.assertEqual(len(row['events']), 2)


if __name__ == '__main__':
    unittest.main()
