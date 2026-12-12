"""The goal row's identity was in the photo path and never written as a field.

Owner 2026-12-12 17:08 Cairo. Measured on the served `match_details` documents: 0 goal rows carried `player_id`,
and the id sat in `player_photo` (`.../Athletes/100959`). It is the same id the events lane publishes: in
`match_events.json` 1,610 rows carry both `player_id` and a photo, and the two agree in 1,610 of 1,610. A row whose
photo carries no `Athletes/<n>` keeps no id.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_match_details_feed as B  # noqa: E402


class TheGoalRowCarriesItsAthleteId(unittest.TestCase):
    PHOTO = 'https://imagecache.365scores.com/image/upload/v17/Athletes/100959'

    def rows(self, events=None, scorers=None):
        return B.goals_block(events or [], scorers or {}, None) or []

    def test_the_id_comes_out_of_the_photo_path(self):
        (row,) = self.rows([{'type': 'goal', 'minute': 33, 'team': 'home',
                             'player_ar': 'إيكر', 'player_photo': self.PHOTO}])
        self.assertEqual(row['player_id'], '100959')
        self.assertEqual(row['player_id_source'], '365sports photo path')

    def test_an_id_the_event_already_has_is_kept(self):
        (row,) = self.rows([{'type': 'goal', 'minute': 5, 'team': 'away', 'player_id': 150075,
                             'player_id_source': '365scores athleteId', 'player_photo': self.PHOTO}])
        self.assertEqual(row['player_id'], 150075)
        self.assertEqual(row['player_id_source'], '365scores athleteId')

    def test_a_goal_with_no_photo_keeps_no_id(self):
        (row,) = self.rows([{'type': 'goal', 'minute': 5, 'team': 'away', 'player_ar': 'اسم'}])
        self.assertIsNone(row['player_id'])
        self.assertIsNone(row['player_id_source'])

    def test_the_scorers_fallback_takes_its_id_too(self):
        rows = self.rows([], {'home': [{'minute': 12, 'player': 'اسم', 'photo': self.PHOTO, 'type': 'goal'}]})
        self.assertEqual(rows[0]['player_id'], '100959')

    def test_the_minute_team_and_name_are_untouched(self):
        (row,) = self.rows([{'type': 'goal', 'minute': 33, 'team': 'home',
                             'player_ar': 'إيكر', 'player_photo': self.PHOTO}])
        self.assertEqual((row['minute'], row['team'], row['player_ar']), (33, 'home', 'إيكر'))
