"""A platform field may not hold the row's own channel name.

Owner 2026-12-09: five «ثمانية 2» broadcasts, a TIME Sport row and an MBC row showed a channel name where the
platform goes - the first five inherited from the published row by the carry. The value can arrive from a source
the same way, so the check sits where every write path converges. A channel that sits on no platform (tv,
terrestrial) carries none, and the row records which value was refused instead of keeping it. An app or a stream
channel is named after its own platform, so there the same name is the platform and stays.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import channel_merge as M  # noqa: E402


def row(channel, cid, kind, platform, match_key='2026-12-08|12:15|ys:150413|ys:1017726'):
    return {'match_key': match_key,
            'broadcasts': [{'channel': channel, 'channel_id': cid, 'channel_kind': kind, 'platform': platform}]}


class TheOwnChannelNameIsNotAPlatform(unittest.TestCase):
    def test_a_tv_row_keeps_no_platform_that_is_its_own_name(self):
        r = row('ثمانية 2', 'thmanyah2', 'tv', 'ثمانية 2')
        rejected = M.reject_channel_name_platforms([r])
        self.assertEqual(r['broadcasts'][0]['platform'], None)
        self.assertEqual(r['broadcasts'][0]['platform_rejected'], 'ثمانية 2')
        self.assertEqual(len(rejected), 1)

    def test_a_terrestrial_row_too(self):
        r = row('TIME Sport', 'time-sport', 'terrestrial', 'TIME Sport')
        M.reject_channel_name_platforms([r])
        self.assertIsNone(r['broadcasts'][0]['platform'])
        self.assertEqual(r['broadcasts'][0]['platform_rejected'], 'TIME Sport')

    def test_an_app_is_named_after_its_platform_and_keeps_it(self):
        r = row('StarzPlay', 'starzplay-admn', 'app', 'StarzPlay')
        self.assertEqual(M.reject_channel_name_platforms([r]), [])
        self.assertEqual(r['broadcasts'][0]['platform'], 'StarzPlay')
        self.assertNotIn('platform_rejected', r['broadcasts'][0])

    def test_another_channels_name_is_a_network_not_this_rows_channel(self):
        """MBC on a Shahid row: the channel is شاهد and MBC is the network it belongs to."""
        r = row('MBC شاهد | رياضة', 'shahid', 'app', 'MBC')
        self.assertEqual(M.reject_channel_name_platforms([r]), [])
        self.assertEqual(r['broadcasts'][0]['platform'], 'MBC')

    def test_a_row_without_a_kind_keeps_its_platform(self):
        """Nothing says this row sits on no platform, so the value is not refused on a guess."""
        r = row('ثمانية 2', 'thmanyah2', None, 'ثمانية 2')
        self.assertEqual(M.reject_channel_name_platforms([r]), [])


class TheValueTheCarryBringsBackIsRefusedToo(unittest.TestCase):
    def test_a_carried_platform_that_is_the_channel_name_is_dropped(self):
        published = {'channel': 'ثمانية 2', 'channel_id': 'thmanyah2', 'channel_kind': 'tv', 'platform': 'ثمانية 2'}
        carry = M.carried_fields(published)
        new = {'channel': 'ثمانية 2', 'channel_id': 'thmanyah2', 'channel_kind': 'tv', 'platform': None}
        for k, v in carry.items():
            if new.get(k) in (None, ''):
                new[k] = v
        self.assertEqual(new['platform'], 'ثمانية 2')          # the carry alone puts it back
        M.reject_channel_name_platforms([{'match_key': 'm', 'broadcasts': [new]}])
        self.assertIsNone(new['platform'])
        self.assertEqual(new['platform_rejected'], 'ثمانية 2')


class TheLossGateLetsATerrestrialRowPublish(unittest.TestCase):
    def test_a_terrestrial_row_that_loses_its_platform_is_recorded_not_blocking(self):
        r = row('TIME Sport', 'time-sport', 'terrestrial', None)
        prev = {M.row_key(r['match_key'], r['broadcasts'][0]): 'TIME Sport'}
        recorded, blocking = M.platform_losses(prev, [r])
        self.assertEqual(len(recorded), 1)
        self.assertEqual(blocking, [])
        self.assertEqual(r['broadcasts'][0]['platform_dropped_from'], 'TIME Sport')


if __name__ == '__main__':
    unittest.main()
