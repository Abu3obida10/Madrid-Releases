"""The ESPN lane may only write a shard from a full sheet, and must never republish a banned host.

Owner 2026-12-13 (parent 04:26): the lane pushed with a bare `git push` and declared no suite, so the rules its own
docstring states - both sides carry eleven starters or nothing is written, the shard joins by the id the centre already
holds, a banned host is never republished as a link - had nothing standing behind them at push time.

These are the pure parts of the lane: `full_sheet`, `side_block`/`player_row`, `shard_name` and `banned_host`. The
fetching and the writing are exercised by running the lane; what is asserted here is what it refuses.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import write_espn_lineups as W  # noqa: E402


def side(n, formation='4-4-2'):
    return {'formation': formation,
            'starters': [{'athlete_id': i, 'jersey': str(i), 'name_latin': 'p%d' % i} for i in range(n)],
            'bench': []}


class AShardIsOnlyWrittenFromAFullSheet(unittest.TestCase):
    def test_both_sides_with_eleven_starters_is_a_full_sheet(self):
        self.assertTrue(W.full_sheet({'lineups': {'home': side(11), 'away': side(11)}}))

    def test_ten_starters_on_one_side_is_not_a_sheet(self):
        self.assertFalse(W.full_sheet({'lineups': {'home': side(11), 'away': side(10)}}))

    def test_a_missing_side_is_not_a_sheet(self):
        self.assertFalse(W.full_sheet({'lineups': {'home': side(11)}}))
        self.assertFalse(W.full_sheet({}))

    def test_the_minimum_is_eleven_and_it_is_the_number_the_check_uses(self):
        self.assertEqual(W.MIN_STARTERS, 11)
        self.assertTrue(W.full_sheet({'lineups': {'home': side(W.MIN_STARTERS),
                                                  'away': side(W.MIN_STARTERS)}}))


class ASideJoinsByTheIdTheCentreHolds(unittest.TestCase):
    def test_every_starter_keeps_its_espn_athlete_id_and_says_its_arabic_name_is_missing(self):
        block = W.side_block(side(11), '2530', 'Real Madrid')
        self.assertEqual(block['team_id'], '2530')
        self.assertEqual(block['team_name_latin'], 'Real Madrid')
        self.assertEqual(len(block['starters']), 11)
        first = block['starters'][0]
        self.assertEqual(first['player_id'], 0)
        # an Arabic name this lane does not have is recorded as missing, never guessed
        self.assertIsNone(first['name_ar'])
        self.assertEqual(first['name_ar_source'], 'missing')

    def test_a_player_carries_no_coordinates_it_was_not_given(self):
        row = W.player_row({'athlete_id': 5, 'name_latin': 'x'})
        self.assertIsNone(row['x'])
        self.assertIsNone(row['y'])
        self.assertTrue(row['photo_missing'])


class AShardName(unittest.TestCase):
    def test_a_name_the_tree_already_has_wins_over_a_new_one(self):
        taken = {'ys:1234': 'ys_1234.json'}
        self.assertEqual(W.shard_name('ys:1234', taken), 'ys_1234.json')

    def test_a_new_key_becomes_a_file_name_without_separators(self):
        self.assertEqual(W.shard_name('ys:9999', {}), 'ys_9999.json')


class ABannedHostIsNeverRepublished(unittest.TestCase):
    def test_a_fotmob_or_sofascore_link_is_named_as_a_banned_host(self):
        self.assertTrue(W.banned_host({'source_url': 'https://www.fotmob.com/match/1'}))
        self.assertTrue(W.banned_host({'source_url': 'https://www.sofascore.com/x'}))
        self.assertFalse(W.banned_host({'source_url': 'https://site.api.espn.com/apis/site/v2/sports/soccer/x/summary'}))


if __name__ == '__main__':
    unittest.main()
