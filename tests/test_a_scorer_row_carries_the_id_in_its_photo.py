"""The identity was in the row all along, inside the photo path, and never written as a field.

Owner 2026-12-12 17:05 Cairo. Measured on the served `competition_scorers.json` (updated_at 14:58:04Z): 0 rows
carried `player_id`, 0 carried `athleteId`, and 1,408 of 1,647 carried `/Athletes/<n>` inside `photo`. The number is
the athlete id: in `match_events.json` 1,610 rows carry both `player_id` and a photo, and the two agree in 1,610 of
1,610. Five scorers matched their `match_events` id by name as well. A row with no photo keeps no id.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_competition_tables as B  # noqa: E402


class ThePhotoPathHoldsTheAthleteId(unittest.TestCase):
    PHOTO = 'https://imagecache.365scores.com/image/upload/f_png,w_96/v17/Athletes/100959'

    def test_the_id_comes_out_of_the_path(self):
        self.assertEqual(B.player_identity({'photo': self.PHOTO}), ('100959', '365sports photo path'))

    def test_a_suffix_after_the_number_does_not_change_it(self):
        for suffix in ('.png', '.jpg', '?x=1', '#a'):
            self.assertEqual(B.player_identity({'photo': self.PHOTO + suffix})[0], '100959', suffix)

    def test_a_pipeline_row_says_it_came_from_the_pipeline(self):
        self.assertEqual(B.player_identity({'player_365_id': 4242})[0], '4242')
        self.assertIn('pipeline', B.player_identity({'player_365_id': 4242})[1])

    def test_no_photo_is_no_id(self):
        for row in ({}, {'photo': None}, {'photo': 'https://imgs.ysscores.com/player/48/no_player.png'},
                    {'photo': 'https://example.test/v17/100959'}):
            self.assertEqual(B.player_identity(row), (None, None), row)

    def test_a_version_segment_is_not_an_id(self):
        # `v17` sits before `Athletes/`, so it can never be the match
        self.assertNotEqual(B.player_identity({'photo': 'https://x/v17/Athletes/5'})[0], '17')
