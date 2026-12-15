"""A channel_kind that the channel name no longer supports is corrected, not kept.

Owner 2026-12-07 (parent): the kind was only ever written into an empty field, so a pair whose channel the source
corrected kept the kind of the name it used to carry - a satellite reading as an app, and nothing could move it.
These tests start from a stale kind and prove it moves, and pin the two limits: a name the classifier cannot place
never overwrites a real kind, and a rebuild that changes nothing changes nothing.
"""
import importlib.util
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

_spec = importlib.util.spec_from_file_location('refresh_channels', os.path.join(ROOT, 'scripts',
                                                                                'refresh_channels.py'))
rc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rc)


def feed_with(**pair):
    return {'matches': [{'match_key': '2026-12-07|19:45|ys:1|ys:2', 'pairs': [pair]}]}


class AStaleKindIsCorrected(unittest.TestCase):
    def test_a_satellite_channel_keeps_the_kind_of_the_name_it_no_longer_carries(self):
        feed = feed_with(channel='beIN SPORTS 1', channel_kind='app')
        filled, corrected = rc.fill_channel_kinds(feed)
        p = feed['matches'][0]['pairs'][0]
        self.assertEqual(p['channel_kind'], 'tv', 'the stale kind was left on a satellite channel')
        self.assertEqual(p['channel_kind_previous'], 'app', 'the kind it replaced has to stay on the pair')
        # the pair is corrected and the row, which carried no kind of its own, is filled from it
        self.assertEqual((filled, corrected), (1, 1))

    def test_an_app_channel_is_corrected_the_other_way_too(self):
        feed = feed_with(channel='شاهد', channel_kind='tv')
        rc.fill_channel_kinds(feed)
        p = feed['matches'][0]['pairs'][0]
        self.assertEqual(p['channel_kind'], 'app')
        self.assertEqual(p['channel_kind_previous'], 'tv')

    def test_the_rows_own_kind_follows_its_primary_pair(self):
        feed = feed_with(channel='beIN SPORTS 1', channel_kind='app')
        feed['matches'][0]['channel_kind'] = 'app'
        rc.fill_channel_kinds(feed)
        m = feed['matches'][0]
        self.assertEqual(m['channel_kind'], 'tv', 'the row kept a kind its primary pair no longer supports')
        self.assertEqual(m['channel_kind_previous'], 'app')

    def test_a_stale_broadcast_kind_is_corrected(self):
        feed = {'matches': [{'match_key': 'k', 'broadcasts': [
            {'channel': 'beIN SPORTS 1', 'channel_kind': 'app'}]}]}
        rc.fill_channel_kinds(feed)
        b = feed['matches'][0]['broadcasts'][0]
        self.assertEqual(b['channel_kind'], 'tv')
        self.assertEqual(b['channel_kind_previous'], 'app')


class TheLimitsHold(unittest.TestCase):
    def test_an_empty_kind_is_still_filled(self):
        feed = feed_with(channel='beIN SPORTS 1')
        filled, corrected = rc.fill_channel_kinds(feed)
        self.assertEqual(feed['matches'][0]['pairs'][0]['channel_kind'], 'tv')
        # the pair and the row it feeds are both filled, and neither records a value it replaced
        self.assertEqual((filled, corrected), (2, 0))
        self.assertNotIn('channel_kind_previous', feed['matches'][0]['pairs'][0])

    def test_a_name_the_classifier_cannot_place_never_overwrites_a_real_kind(self):
        # 2026-12-15 (owner): 'Al Kass 1' stopped being unplaceable - the registry now carries it as an alias of
        # `alkassone`, so channel_kind_of answers 'tv'. The name here is one the registry does not carry, which is
        # what this test measures.
        self.assertEqual(rc.channel_kind_of('Sports X 9'), 'unknown')
        feed = feed_with(channel='Sports X 9', channel_kind='tv')
        rc.fill_channel_kinds(feed)
        self.assertEqual(feed['matches'][0]['pairs'][0]['channel_kind'], 'tv',
                         'an unknown classification overwrote a kind we already had')

    def test_a_second_run_changes_nothing(self):
        feed = feed_with(channel='beIN SPORTS 1', channel_kind='app')
        rc.fill_channel_kinds(feed)
        before = repr(feed)
        filled, corrected = rc.fill_channel_kinds(feed)
        self.assertEqual((filled, corrected), (0, 0), 'a rebuild moved a kind that was already right')
        self.assertEqual(repr(feed), before)


if __name__ == '__main__':
    unittest.main()
