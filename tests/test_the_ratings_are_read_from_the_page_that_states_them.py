#!/usr/bin/env python3
"""The club rating and the numbers beside the names come off the match page, and a row without them says why.

Owner 2026-12-18 (parent 02:46 Cairo): the ratings are content on the screen and a truthful reason is not a
substitute for them. Both facts were on a page this build already fetches and were thrown away: the club rating at
`lineup.<side>Team.rating` and every player's `performance.rating`.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_match_details_feed as b  # noqa: E402

PAGE = {
    'source_url': 'https://www.fotmob.com/match/1', 'read_at_utc': '2026-12-18T02:47:00Z',
    'kickoff_utc': '2026-12-10T13:00:00.000Z',
    'team_rating': {'home': 7.1, 'away': 6.8},
    'player_ratings': {'home': {'id:11': 7.35, 'name:Guille Ponce': 7.35},
                       'away': {'id:22': 6.1, 'name:Baba Camara': 6.1}},
}


def _doc():
    return {'kickoff_utc': '2026-12-10T13:00:00.000Z', 'players': {'home': {'stars': [{'name_latin': 'Guille Ponce', 'player_id': 11},
                                           {'name_latin': 'Nobody Rated', 'player_id': 99}],
                                 'numbers_absent': 'not_read: nothing read this'},
                        'away': {'stars': [{'name_latin': 'Baba Camara', 'player_id': 22}]}},
            'absent': {'team_rating': 'not_read: no source this build reads states a club rating',
                       'players.home.stars.0.numbers': 'not_read: nothing read this',
                       'players.home.stars.1.numbers': 'not_read: nothing read this'}}


class TheRatingsLand(unittest.TestCase):
    def test_the_club_rating_is_written_with_its_page(self):
        doc = b.fill_the_ratings(_doc(), PAGE)
        self.assertEqual(7.1, doc['team_rating']['home']['value'])
        self.assertEqual('https://www.fotmob.com/match/1', doc['team_rating']['home']['source_url'])
        self.assertNotIn('team_rating', doc['absent'])

    def test_a_player_the_page_rates_gets_the_number_and_loses_the_reason(self):
        doc = b.fill_the_ratings(_doc(), PAGE)
        self.assertEqual(7.35, doc['players']['home']['stars'][0]['numbers'])
        self.assertNotIn('players.home.stars.0.numbers', doc['absent'])

    def test_a_player_the_page_does_not_rate_keeps_its_reason(self):
        doc = b.fill_the_ratings(_doc(), PAGE)
        self.assertIsNone(doc['players']['home']['stars'][1].get('numbers'))
        self.assertIn('players.home.stars.1.numbers', doc['absent'])

    def test_a_side_fully_rated_stops_carrying_the_block_reason(self):
        doc = b.fill_the_ratings(_doc(), PAGE)
        # home still has one unrated star, so its block reason stands; away is complete and loses it
        self.assertIn('numbers_absent', doc['players']['home'])
        self.assertEqual(6.1, doc['players']['away']['stars'][0]['numbers'])

    def test_a_failed_read_changes_nothing_but_writes_why(self):
        doc = _doc()
        self.assertEqual(doc, b.fill_the_ratings(doc, {'source_url': 'u'}))
        timed_out = b.fill_the_ratings(_doc(), {'error': 'TimeoutError: timed out'})
        self.assertTrue(timed_out['absent']['team_rating'].startswith('source_unreachable:'), timed_out['absent'])
        spent = b.fill_the_ratings(_doc(), {'error': 'read_budget_exhausted: the read phase used its 900 seconds'})
        self.assertTrue(spent['absent']['team_rating'].startswith('read_budget_exhausted:'))

    def test_a_page_for_another_match_puts_nothing_on_the_row(self):
        page = dict(PAGE, kickoff_utc='2026-12-11T13:00:00.000Z')
        doc = _doc()
        self.assertEqual(doc, b.fill_the_ratings(doc, page))

    def test_a_page_that_states_no_rating_says_so(self):
        page = dict(PAGE, team_rating={}, player_ratings={})
        doc = b.fill_the_ratings(_doc(), page)
        self.assertTrue(doc['absent']['team_rating'].startswith('probed_empty:'), doc['absent']['team_rating'])

    def test_a_row_that_has_everything_asks_for_no_page(self):
        doc = b.fill_the_ratings(_doc(), PAGE)
        self.assertFalse(b.ratings_wanted({'team_rating': doc['team_rating'],
                                           'players': {'home': {'stars': [{'numbers': 7.1}]},
                                                       'away': {'stars': [{'numbers': 6.0}]}}}))
        self.assertTrue(b.ratings_wanted({'players': {'home': {'stars': [{'numbers': None}]}}}))
        self.assertFalse(b.ratings_wanted({'team_rating': {'home': {'value': 7.1}},
                                           'players': {'home': {'stars': [{'numbers': 7.1}]},
                                                       'away': {'stars': [{'numbers': 6.0}]}}}))


class ThePageCarriesThem(unittest.TestCase):
    def test_the_parser_reads_the_two_facts(self):
        import json
        lineup = {'homeTeam': {'rating': 7.1, 'starters': [{'id': 11, 'name': 'Guille Ponce',
                                                            'performance': {'rating': 7.35}}]},
                  'awayTeam': {'rating': 6.8, 'subs': [{'id': 22, 'name': 'Baba Camara',
                                                        'performance': {'rating': 6.1}}]}}
        box = {'Match Date': {'utcTime': '2026-12-10T13:00:00.000Z'}, 'Referee': {'text': 'X'}}
        html = ('<html><script id="__NEXT_DATA__" type="application/json">'
                + json.dumps({'props': {'pageProps': {'content': {'lineup': lineup,
                                                                  'matchFacts': {'infoBox': box}}}}})
                + '</script></html>')
        page = b.parse_match_page(html)
        self.assertEqual({'home': 7.1, 'away': 6.8}, page['team_rating'])
        self.assertEqual(7.35, page['player_ratings']['home']['id:11'])
        self.assertEqual(6.1, page['player_ratings']['away']['name:Baba Camara'])


if __name__ == '__main__':
    unittest.main()
