"""A rating read off a refused page is not published, and the row says why; a permitted side keeps its numbers.

Owner 2026-12-12 (parent): measured on the served document `2026_12_10_17_45_ys_9752_ys_7758`, `players.home` carried
`value_source_banned_host: www.fotmob.com` with a `rating` of 8.02 beside a player's name, while `players.away` carried
no marker and numbers read from the 365 game endpoint. The 365 payload states no rating for any player, so the honest
state is that the rating is not ours to publish.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

import build_match_details_feed as B  # noqa: E402


def doc(home_row, away_row):
    return {'players': {'home': {'stars': [dict(home_row)]},
                        'away': {'stars': [dict(away_row)]}}}


class ARefusedRatingIsNotPublished(unittest.TestCase):
    def setUp(self):
        # 2026-12-13 (parent): these cases carry a marker in the document and used to pass on it alone - the
        # marker was read as the policy. With the owner's decision (856fc1eb1) only `publish_guard.BANNED_HOSTS`
        # bans a host, so the ban is set here and each case tests the behaviour its name states: a value whose
        # source is refused comes off, a value a permitted source supplied is left exactly as it is.
        self._banned_hosts = B.publish_guard.BANNED_HOSTS
        B.publish_guard.BANNED_HOSTS = ('fotmob.com',)

    def tearDown(self):
        B.publish_guard.BANNED_HOSTS = self._banned_hosts


    def test_a_banned_row_loses_its_numbers_and_keeps_the_reason(self):
        d = doc({'name_ar': 'محمد صلاح', 'value_source_banned_host': 'www.fotmob.com',
                 'numbers': {'goals': 10, 'rating': 8.02}},
                {'name_ar': 'حارس', 'numbers': {'goals': 0, 'minutes': 31}})
        self.assertEqual(1, B.drop_banned_player_numbers(d))
        self.assertNotIn('numbers', d['players']['home']['stars'][0])
        self.assertIn('players.home.stars.0.numbers', d['absent'])
        self.assertIn('not_permitted_source', d['absent']['players.home.stars.0.numbers'])

    def test_a_permitted_side_keeps_its_numbers(self):
        d = doc({'name_ar': 'محمد صلاح', 'value_source_banned_host': 'www.fotmob.com', 'numbers': {'rating': 8.02}},
                {'name_ar': 'حارس', 'numbers': {'goals': 0, 'minutes': 31}})
        B.drop_banned_player_numbers(d)
        self.assertEqual({'goals': 0, 'minutes': 31}, d['players']['away']['stars'][0]['numbers'])

    def test_a_block_that_lost_every_number_says_so(self):
        d = doc({'name_ar': 'أ', 'value_source_banned_host': 'www.fotmob.com', 'numbers': {'rating': 7.1}},
                {'name_ar': 'ب', 'numbers': {'goals': 1}})
        B.drop_banned_player_numbers(d)
        self.assertIn('numbers_absent', d['players']['home'])
        self.assertNotIn('numbers_absent', d['players']['away'])

    def test_a_document_with_no_players_is_left_alone(self):
        d = {'match_key': 'k'}
        self.assertEqual(0, B.drop_banned_player_numbers(d))


if __name__ == '__main__':
    unittest.main()
