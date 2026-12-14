"""The 365scores read lane caps its pages, reads the next 48 hours first, and records every attempt.

Owner 2026-12-13 (parent): the lane now runs inside the centre's cycle under a page cap, so the order is the
priority and the attempt is a recorded fact rather than a gap.
"""
import importlib.util
import os
import sys
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
_spec = importlib.util.spec_from_file_location('backfill_venue_referee_365',
                                               os.path.join(ROOT, 'scripts', 'backfill_venue_referee_365.py'))
lane = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lane)


def _kickoff(hours_ahead):
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(time.time() + hours_ahead * 3600))


class TheLaneCapsAndOrders(unittest.TestCase):
    def test_a_fixture_inside_the_next_48_hours_is_read_before_an_older_one(self):
        centre = {'matches': [
            {'match_key': 'old', 'kickoff_utc': _kickoff(-24), 'stadium_ar_absent': 'not_probed'},
            {'match_key': 'soon', 'kickoff_utc': _kickoff(6), 'stadium_ar_absent': 'not_probed'},
        ]}
        ids = {'old': {'game_365_id': '1'}, 'soon': {'game_365_id': '2'}}
        order = [k for k, _g, _w in lane.targets(centre, ids)]
        self.assertEqual(['soon', 'old'], order)

    def test_a_row_with_a_venue_and_a_referee_and_a_page_is_not_a_target(self):
        centre = {'matches': [{'match_key': 'done', 'kickoff_utc': _kickoff(2), 'stadium_ar': 'استاد',
                               'referee_ar': 'حكم', 'source_url': 'https://example.test/page',
                               'score_home': 1, 'score_away': 0}]}
        ids = {'done': {'game_365_id': '9'}}
        self.assertEqual([], lane.targets(centre, ids))

    def test_a_score_with_no_page_is_a_target(self):
        centre = {'matches': [{'match_key': 'k', 'kickoff_utc': _kickoff(2), 'stadium_ar': 'استاد',
                               'referee_ar': 'حكم', 'score_home': 1, 'score_away': 0}]}
        ids = {'k': {'game_365_id': '9'}}
        self.assertEqual([('k', '9', 'score')], lane.targets(centre, ids))

    # 2026-12-14 (parent): 106 started rows published the referee in Latin and nothing in Arabic, and this lane
    # never visited them because a Latin name left `referee_ar_absent` unwritten - the row read as "no gap".
    def test_a_referee_named_only_in_latin_is_a_target(self):
        centre = {'matches': [{'match_key': 'k', 'kickoff_utc': _kickoff(-24), 'stadium_ar': 'استاد',
                               'referee_ar': None, 'referee_latin': 'Francois Letexier',
                               'status': 'finished', 'source_url': 'https://example.test/page',
                               'score_home': 2, 'score_away': 1}]}
        ids = {'k': {'game_365_id': '9'}}
        self.assertEqual([('k', '9', 'referee_arabic')], lane.targets(centre, ids))

    def test_a_referee_that_is_already_arabic_is_not_a_target(self):
        centre = {'matches': [{'match_key': 'k', 'kickoff_utc': _kickoff(-24), 'stadium_ar': 'استاد',
                               'referee_ar': 'فرانسوا ليتكسير', 'referee_latin': 'Francois Letexier',
                               'status': 'finished', 'source_url': 'https://example.test/page',
                               'score_home': 2, 'score_away': 1}]}
        ids = {'k': {'game_365_id': '9'}}
        self.assertEqual([], lane.targets(centre, ids))

    def test_the_page_cap_defaults_to_500(self):
        import inspect
        src = inspect.getsource(lane.main)
        self.assertIn("'--max-pages', type=int, default=500", src)


if __name__ == '__main__':
    unittest.main()
