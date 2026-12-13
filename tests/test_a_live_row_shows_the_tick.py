#!/usr/bin/env python3
"""The live-score guard names a row whose score is not the score behind it, and counts a row with no tick."""
import importlib.util
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location(
    'guard_live_tick', os.path.join(HERE, '..', 'scripts', 'check_a_live_row_shows_the_tick.py'))
g = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(g)


def _row(key='k1', sh=2, sa=0, score=None, status='live'):
    rec = {'match_key': key, 'status': status, 'score_home': sh, 'score_away': sa}
    if score is not None:
        rec['score'] = score
    return rec


def _ticks(**kw):
    return {'matches': {k: v for k, v in kw.items()}}


class TheLiveGuard(unittest.TestCase):

    def test_the_overlay_contradiction_is_named(self):
        c = {'matches': [_row(score={'home': 2, 'away': 1})]}
        err = g.check(c, _ticks(k1={'home_goals': 2, 'away_goals': 1}))
        self.assertIn('k1', err)
        self.assertIn('score=2-1', err)

    def test_a_live_row_that_lags_the_tick_is_named(self):
        c = {'matches': [_row(sh=2, sa=0, score={'home': 2, 'away': 0})]}
        err = g.check(c, _ticks(k1={'home_goals': 2, 'away_goals': 1}))
        self.assertIn('the tick says 2-1', err)

    def test_a_row_that_agrees_passes(self):
        c = {'matches': [_row(sh=2, sa=1, score={'home': 2, 'away': 1})]}
        self.assertIsNone(g.check(c, _ticks(k1={'home_goals': 2, 'away_goals': 1})))

    def test_a_live_row_with_no_tick_is_counted_not_failed(self):
        c = {'matches': [_row(score={'home': 2, 'away': 0})]}
        self.assertIsNone(g.check(c, _ticks()))

    def test_a_finished_row_is_not_compared_to_the_tick(self):
        c = {'matches': [_row(sh=1, sa=0, score={'home': 1, 'away': 0}, status='finished')]}
        self.assertIsNone(g.check(c, _ticks(k1={'home_goals': 2, 'away_goals': 1})))


if __name__ == '__main__':
    unittest.main()
