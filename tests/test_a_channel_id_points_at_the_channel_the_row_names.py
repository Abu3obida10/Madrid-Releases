"""A published channel id names the channel the entry prints, not a tombstone and not another channel.

Owner 2026-12-15 11:27 Cairo (parent): two ids in the published `match_channels.json` named the wrong channel, found
by `tests/test_channel_id_registry.py::test_no_channel_name_carries_ids_that_disagree` (343 names carry an id, 2
disagree). The fill skips a tombstone when it looks a name up, so an id already on the row was never rewritten:

  - `alkassone2` is a tombstone (`merged_into: alkassone`) and stood on six rows printed `Al Kass One`;
  - `sporttv1tv1` («Sport TV 1 (Å TV 1)») stood on the row printed `Sport TV 1`, whose registry channel is
    `sporttv1`. They are NOT merged - there is no evidence they are one channel - so the row is corrected and the
    registry is left alone.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import channel_merge as cm  # noqa: E402

REGISTRY = [
    {'channel_id': 'alkassone', 'channel_ar': 'Al Kass One'},
    {'channel_id': 'alkassone2', 'channel_ar': 'Al Kass One 2', 'merged_into': 'alkassone'},
    {'channel_id': 'sporttv1', 'channel_ar': 'Sport TV 1'},
    {'channel_id': 'sporttv1tv1', 'channel_ar': 'Sport TV 1 (Å TV 1)'},
    {'channel_id': 'a1', 'channel_ar': 'Chain A'},
    {'channel_id': 'a2', 'channel_ar': 'Chain B', 'merged_into': 'a3'},
    {'channel_id': 'a3', 'channel_ar': 'Chain C', 'merged_into': 'a1'},
]


def row(name, cid, key='broadcasts'):
    return {'match_key': 'k', key: [{'channel': name, 'channel_id': cid}]}


class AnIdPointsAtTheChannelTheRowNames(unittest.TestCase):
    def test_an_id_on_a_tombstone_becomes_the_target(self):
        rows = [row('Al Kass One', 'alkassone2')]
        self.assertEqual({'tombstone': 1, 'name': 0}, cm.point_every_id_at_the_channel_it_names(rows, REGISTRY))
        self.assertEqual('alkassone', rows[0]['broadcasts'][0]['channel_id'])

    def test_a_chain_is_followed_to_its_end(self):
        rows = [row('Chain A', 'a2')]
        cm.point_every_id_at_the_channel_it_names(rows, REGISTRY)
        self.assertEqual('a1', rows[0]['broadcasts'][0]['channel_id'])

    def test_an_id_naming_another_channel_gives_way_to_the_name_on_the_row(self):
        rows = [row('Sport TV 1', 'sporttv1tv1', key='pairs')]
        self.assertEqual({'tombstone': 0, 'name': 1}, cm.point_every_id_at_the_channel_it_names(rows, REGISTRY))
        self.assertEqual('sporttv1', rows[0]['pairs'][0]['channel_id'])

    def test_an_id_whose_own_name_is_the_name_on_the_row_is_left_alone(self):
        rows = [row('Sport TV 1 (Å TV 1)', 'sporttv1tv1')]
        self.assertEqual({'tombstone': 0, 'name': 0}, cm.point_every_id_at_the_channel_it_names(rows, REGISTRY))
        self.assertEqual('sporttv1tv1', rows[0]['broadcasts'][0]['channel_id'])

    def test_a_name_the_registry_does_not_carry_changes_nothing(self):
        rows = [row('Some Unlisted Channel', 'sporttv1tv1')]
        self.assertEqual({'tombstone': 0, 'name': 0}, cm.point_every_id_at_the_channel_it_names(rows, REGISTRY))
        self.assertEqual('sporttv1tv1', rows[0]['broadcasts'][0]['channel_id'])

    def test_an_entry_with_no_id_is_not_given_one_here(self):
        rows = [{'match_key': 'k', 'broadcasts': [{'channel': 'Al Kass One'}]}]
        self.assertEqual({'tombstone': 0, 'name': 0}, cm.point_every_id_at_the_channel_it_names(rows, REGISTRY))
        self.assertNotIn('channel_id', rows[0]['broadcasts'][0])

    def test_the_correction_says_which_rule_moved_it(self):
        rows = [row('Al Kass One', 'alkassone2')]
        cm.point_every_id_at_the_channel_it_names(rows, REGISTRY)
        self.assertIn('merged', rows[0]['broadcasts'][0]['channel_id_source'])


if __name__ == '__main__':
    unittest.main()
