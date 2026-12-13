#!/usr/bin/env python3
"""The score/goals guard names the row and decides nothing; known rows are counted, not failed."""
import importlib.util
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location(
    'guard_score_goals', os.path.join(HERE, '..', 'scripts', 'check_a_score_matches_its_goals.py'))
guard = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(guard)


def _centre(rows):
    return {'matches': rows}


def _row(key, sh, sa, scorers=None, url=None, verified=None):
    rec = {'match_key': key, 'status': 'finished', 'score_home': sh, 'score_away': sa,
           'scorers': scorers if scorers is not None else {'home': [], 'away': []}}
    if url:
        rec['score_read_url'] = url
    if verified is not None:
        rec['score_verified'] = verified
    return rec


def _events(rows):
    return {'matches': rows}


class TheGuard(unittest.TestCase):

    def test_a_row_whose_events_add_up_passes(self):
        c = _centre([_row('k1', 2, 1, {'home': [1, 2], 'away': [3]}, url='http://p')])
        e = _events([{'match_key': 'k1', 'events': [{'type': 'goal'}] * 3}])
        self.assertIsNone(guard.check(c, e))

    def test_a_row_whose_events_do_not_add_up_fails_and_is_named(self):
        c = _centre([_row('k1', 2, 0, {'home': [1, 2], 'away': []}, url='http://p')])
        e = _events([{'match_key': 'k1', 'events': [{'type': 'goal'}] * 4}])
        err = guard.check(c, e)
        self.assertIn('k1', err)
        self.assertIn('goals=4', err)
        self.assertIn('score=2-0', err)

    def test_the_centre_list_disagreeing_fails_too(self):
        c = _centre([_row('k2', 1, 0, {'home': [1, 2], 'away': []}, url='http://p')])
        self.assertIn('centre scorers=2', guard.check(c, _events([])))

    def test_a_withheld_list_is_counted_not_failed(self):
        c = _centre([_row('k3', 2, 0, {'home': [1, 2], 'away': []}, url='http://p', verified=False)])
        e = _events([{'match_key': 'k3', 'events': [],
                      'events_withheld': {'events_total': 4, 'score_total': 2}}])
        self.assertIsNone(guard.check(c, e))

    def test_a_score_with_no_page_is_counted_not_failed(self):
        c = _centre([_row('k4', 0, 0, {'home': [], 'away': []}, verified=False)])
        self.assertIsNone(guard.check(c, _events([])))

    def test_a_zero_zero_with_no_list_is_not_a_disagreement(self):
        c = _centre([_row('k5', 0, 0)])
        self.assertIsNone(guard.check(c, _events([{'match_key': 'k5', 'events': []}])))

    def test_an_unfinished_row_is_not_measured(self):
        rec = _row('k6', 1, 0, {'home': [1, 2], 'away': []})
        rec['status'] = 'live'
        self.assertIsNone(guard.check(_centre([rec]), _events([])))


if __name__ == '__main__':
    unittest.main()
