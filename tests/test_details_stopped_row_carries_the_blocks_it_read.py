#!/usr/bin/env python3
"""A stopped row carries the blocks this build read, and only fills gaps the published row has.

A stop withholds a field the build cannot prove. It is not a reason to drop a block the build is holding: the XI,
the table, the rating, the scorer and the channel were being thrown away with the field that stopped the row, so a
fixture that lost its venue also lost everything read beside it. These pin the merge: a missing block is filled, a
value the published row already carries is never overwritten, and the list of carried blocks stays separate from
the ten blocks the stop rule judges.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import build_match_details_feed as feed  # noqa: E402


def block(name, value=1):
    return {'value': value, 'source': 'match_stats.json -> %s' % name, 'read_at_utc': '2026-12-10T09:36:39Z',
            'computed': False}


class TestCarriedBlocksList(unittest.TestCase):
    def test_the_landed_blocks_are_carried(self):
        for key in ('player_stats', 'lineups', 'channel', 'commentators', 'standings', 'scorers'):
            self.assertIn(key, feed.CARRIED_BLOCKS, key)

    def test_the_stop_rule_list_is_not_widened(self):
        for key in feed.CARRIED_BLOCKS:
            self.assertNotIn(key, feed.HAS_FIELDS, key)

    def test_the_team_blocks_are_named(self):
        self.assertEqual(('table_full', 'team_rating', 'top_scorer', 'assists_leader'),
                         feed.TEAM_CARRIED_BLOCKS)


class TestTeamBlocksCarried(unittest.TestCase):
    def test_a_side_the_stopped_row_lacks_is_taken_whole(self):
        built = {'home': {'table_full': block('table_full'), 'team_rating': block('team_rating')}}
        merged, carried = feed.team_blocks_carried({}, built)
        self.assertEqual(built['home'], merged['home'])
        self.assertEqual({('table_full', 'home'), ('team_rating', 'home')}, set(carried))

    def test_a_missing_block_is_filled_on_a_side_that_exists(self):
        kept = {'home': {'stars': [{'name_ar': 'x'}], 'provenance': {'stars': {'source': 'team page'}}}}
        built = {'home': {'table_full': block('table_full'),
                          'provenance': {'table_full': {'source': 'match_stats.json -> teamInfo.home.table'}}}}
        merged, carried = feed.team_blocks_carried(kept, built)
        self.assertEqual([{'name_ar': 'x'}], merged['home']['stars'])
        self.assertEqual(1, merged['home']['table_full']['value'])
        self.assertIn('table_full', merged['home']['provenance'])
        self.assertIn('stars', merged['home']['provenance'])
        self.assertEqual([('table_full', 'home')], carried)

    def test_a_value_the_published_row_carries_is_never_overwritten(self):
        kept = {'home': {'team_rating': block('old', 6.0)}}
        built = {'home': {'team_rating': block('new', 9.9)}}
        merged, carried = feed.team_blocks_carried(kept, built)
        self.assertIsNone(merged)
        self.assertEqual([], carried)

    def test_nothing_to_carry_returns_no_merge(self):
        self.assertEqual((None, []), feed.team_blocks_carried({'home': {}}, {}))
        self.assertEqual((None, []), feed.team_blocks_carried(None, {'home': {'team_rating': block('r')}}))
        self.assertEqual((None, []), feed.team_blocks_carried({'home': {}}, None))

    def test_an_unknown_sub_key_is_not_carried(self):
        merged, carried = feed.team_blocks_carried({'home': {}}, {'home': {'something_new': block('x')}})
        self.assertIsNone(merged)
        self.assertEqual([], carried)


if __name__ == '__main__':
    unittest.main()
