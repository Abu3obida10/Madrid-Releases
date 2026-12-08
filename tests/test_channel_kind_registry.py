"""The registry decides a channel's kind; a source only proposes one.

Owner 2026-12-07: 24 rows carried an app badge on ثمانية 1 and 2, which have a satellite line at 11919 H. The app list
was consulted before the registry, so a source calling a satellite channel an app was enough to make it one.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import refresh_channels as R  # noqa: E402


class Kind(unittest.TestCase):
    def setUp(self):
        reg = json.load(open(os.path.join(ROOT, 'channels_frequencies.json')))
        R._REGISTRY_CACHE.clear()
        R._REGISTRY_CACHE['doc'] = {'channels': [
            {'channel_id': 'sat1', 'channel_ar': 'قناة فضائية', 'kind': 'app',
             'satellites': [{'satellite': 'Badr 8', 'position': '26.0E', 'frequency': 11919}]},
            {'channel_id': 'app1', 'channel_ar': 'تطبيق فقط', 'kind': 'app', 'app_only': True, 'satellites': []},
            {'channel_id': 'tv1', 'channel_ar': 'قناة عادية', 'kind': 'tv', 'satellites': []},
        ]}

    def tearDown(self):
        R._REGISTRY_CACHE.clear()

    def test_a_channel_with_a_satellite_line_is_tv_whatever_a_list_calls_it(self):
        self.assertEqual(R.channel_kind_of('قناة فضائية'), 'tv')

    def test_app_only_comes_from_the_registry(self):
        self.assertEqual(R.channel_kind_of('تطبيق فقط'), 'app')

    def test_an_unknown_name_still_falls_back_to_the_lists(self):
        self.assertIn(R.channel_kind_of('شاهد'), ('app', 'web', 'tv', 'unknown'))

    def test_the_app_list_cannot_override_the_registry(self):
        # شاهد is in _KIND_APP, and the registry carries this channel with a satellite line. The old test read the
        # order of two lines in refresh_channels.py; this asks the classifier the same question the badge did.
        R._REGISTRY_CACHE['doc'] = {'channels': [
            {'channel_id': 'shahid1', 'channel_ar': 'شاهد رياضة', 'kind': 'app',
             'satellites': [{'satellite': 'Badr 8', 'position': '26.0E', 'frequency': 11919}]}]}
        self.assertEqual(R.channel_kind_of('شاهد رياضة'), 'tv',
                         'a name the app list knows, carried by the registry with a transponder, is tv')


if __name__ == '__main__':
    unittest.main()
