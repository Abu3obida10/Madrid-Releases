"""The squad rows come off the team page, and a predicted XI says why it is absent.

2026-12-14 (parent 03:08 Cairo). Measured across the 1,265 published shards that night: `players.<side>.rows`
did not exist in any of them (2,530 side-slots, zero rows) while 405 of 410 team blocks carry `players[]` and 394
carry 18 or more; and `lineups.predicted` did not exist at all, while 222 clubs carry one lineup and none carries
the three a derivation would need.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

from scripts import build_match_details_feed as feed

TB = {
    'source_url': 'https://www.fotmob.com/teams/10011/squad/austria-wien',
    'read_at_utc': '2026-12-14T01:00:00Z',
    'stars': [{'player_id': 1, 'name_latin': 'Star One'}],
    'players': [
        {'player_id': 176431, 'shirt_number': 1, 'position': 'GK', 'photo': 'https://img/1.png',
         'name_latin': 'Samuel Sahin', 'name_ar': 'سامويل شاهين', 'name_ar_source': 'curated'},
        {'player_id': 2, 'shirt_number': 4, 'position': 'CB', 'photo': 'https://img/2.png',
         'name_latin': 'Defender Two', 'name_ar': 'مدافع', 'name_ar_source': 'generated'},
    ],
}


class TheSquadComesOffTheTeamPage(unittest.TestCase):
    def test_rows_are_the_whole_squad_with_their_ids_and_their_name_source(self):
        block = feed.players_block('home', TB, {})
        rows = block['rows']
        self.assertEqual(2, len(rows))
        self.assertEqual(2, block['rows_count'])
        self.assertEqual(176431, rows[0]['player_id'])
        self.assertEqual('GK', rows[0]['position'])
        self.assertEqual('https://img/1.png', rows[0]['photo'])
        self.assertEqual('generated', rows[1]['name_ar_source'])

    def test_the_three_stars_are_untouched(self):
        block = feed.players_block('home', TB, {})
        self.assertEqual(1, len(block['stars']))
        self.assertEqual('stars' in block, True)

    def test_rows_are_capped_at_twenty(self):
        tb = {'players': [{'player_id': i, 'shirt_number': i, 'name_latin': 'P%d' % i,
                           'name_ar': 'لاعب', 'position': 'CM'} for i in range(1, 31)]}
        block = feed.players_block('home', tb, {})
        self.assertEqual(20, len(block['rows']))

    def test_a_team_page_with_nothing_on_it_still_returns_nothing(self):
        self.assertIsNone(feed.players_block('home', {}, {}))


class APredictedElevenSaysWhyItIsAbsent(unittest.TestCase):
    def test_a_document_with_no_lineups_gets_the_word_and_the_reason(self):
        doc = {}
        self.assertTrue(feed.mark_predicted_lineups_absent(doc))
        self.assertEqual('not_enough_lineups', doc['lineups']['predicted']['absent'])
        self.assertEqual('not_enough_lineups', doc['absent']['lineups.predicted'])

    def test_a_predicted_block_that_already_exists_is_left_alone(self):
        doc = {'lineups': {'predicted': {'home': {'formation': '4-3-3'}}}}
        self.assertFalse(feed.mark_predicted_lineups_absent(doc))
        self.assertNotIn('absent', doc['lineups']['predicted'])


if __name__ == '__main__':
    unittest.main()
