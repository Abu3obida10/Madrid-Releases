#!/usr/bin/env python3
"""The saved 365 witness for Trabzonspor x Jablonec states 2-0, and the backfill turns it into our row's sides.

The served centre carried no score for 2026-12-10|17:45|ys:9752|ys:7758 and one away goal at 60 by a player the
365 page does not name as a scorer. The page itself, saved at 18:09:22Z with sha256 f9aca81d037806c6, states
طرابزون سبور 2.0 to يابلونك 0.0, ended, with two goal events, both competitor 950 (the home side), at 34 and 90+2.
This holds the one step that decides whether that page can become this row's score, with no network: the parse, the
status, and the side orientation against the centre row's own Arabic names.
"""
import datetime as dt
import json
import os
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import backfill_scores as B  # noqa: E402

KEY = '2026-12-10|17:45|ys:9752|ys:7758'


def the_game():
    """The fields of game 4828859 that decide the score, copied from the saved response."""
    return {'id': 4828859, 'startTime': '2026-12-10T19:45:00+02:00', 'statusText': 'انتهت', 'statusGroup': 4,
            'competitionDisplayName': 'الدوري الأوروبي - الدوري',
            'homeCompetitor': {'id': 950, 'name': 'طرابزون سبور', 'score': 2.0},
            'awayCompetitor': {'id': 1800, 'name': 'يابلونك', 'score': 0.0},
            'events': [{'competitorId': 950, 'gameTime': 34.0, 'addedTime': 0, 'playerId': 525431,
                        'eventType': {'id': 1}},
                       {'competitorId': 950, 'gameTime': 90.0, 'addedTime': 2, 'playerId': 84369,
                        'eventType': {'id': 1}}]}


def the_centre_row():
    """The row as the served centre carries it: no score, and the Arabic names the orientation compares."""
    return {'match_key': KEY, 'home_ar': 'طرابزون سبور', 'away_ar': 'يابلونك', 'score': None,
            'status': 'finished', 'kickoff_utc': '2026-12-10T17:45:00Z'}


class TheSavedWitnessGivesTwoNil(unittest.TestCase):
    def test_the_page_parses_to_two_nil_and_ended(self):
        read = B.parse_365(the_game(), '2026-12-12T18:12:31Z')
        self.assertEqual((2, 0), B.score_pair(read))
        self.assertEqual('ended', B.read_status(read))
        self.assertEqual(['طرابزون سبور', 'يابلونك'], read['names'])

    def test_the_page_is_this_fixture_the_straight_way_round(self):
        read = B.parse_365(the_game(), '2026-12-12T18:12:31Z')
        oriented, why = B.orient(read, the_centre_row())
        self.assertIsNotNone(oriented, why)
        self.assertEqual('straight', oriented['side_order'])
        self.assertEqual((2, 0), B.score_pair(oriented))

    def test_the_served_row_is_a_candidate_for_the_backfill(self):
        """Eligibility on the actual input copy: the served centre, at the moment this was measured."""
        centre = json.loads(subprocess.run(['git', '-C', ROOT, 'show', 'origin/main:match_center.json'],
                                           capture_output=True, text=True).stdout or '{"matches": []}')
        rows = centre.get('matches') or []
        if not rows:
            self.skipTest('match_center.json is not readable from this checkout')
        candidates, _skipped = B.select(rows, dt.datetime(2026, 12, 12, 18, 20, tzinfo=dt.timezone.utc))
        keys = [c.get('match_key') for c in candidates]
        self.assertIn(KEY, keys, 'the row must be a candidate or the backfill cannot reach it')


if __name__ == '__main__':
    unittest.main()
