"""A read the API could not answer is unknown, and unknown does not exit 0."""
import importlib.util
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_spec = importlib.util.spec_from_file_location(
    'lane_read', os.path.join(ROOT, 'pipeline', 'channels_lane', 'code', 'lane_read.py'))
lane_read = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lane_read)


class TheJudge(unittest.TestCase):
    def setUp(self):
        self._sha = lane_read.latest_sha
        self._get = lane_read.get
        self._quota = lane_read.quota_left
        lane_read.quota_left = lambda: (0, '2026-12-18T03:00:00Z')

    def tearDown(self):
        lane_read.latest_sha = self._sha
        lane_read.get = self._get
        lane_read.quota_left = self._quota

    def test_a_quota_failure_is_unknown_and_exits_3(self):
        lane_read.latest_sha = lambda path: (None, 'commits API HTTP 403')
        lane_read.get = lambda url, timeout=45: json.dumps({'updated_at': '2026-12-18T02:00:00Z'}).encode()
        self.assertEqual(3, lane_read.main(['match_channels.json', '--judge', '--newer-than', '2026-12-18T01:00:00Z']))

    def test_the_unknown_read_says_main_cachebust_and_no_sha(self):
        lane_read.latest_sha = lambda path: (None, 'commits API HTTP 403')
        lane_read.get = lambda url, timeout=45: b'{"updated_at": "2026-12-18T02:00:00Z"}'
        got = lane_read.read('match_channels.json')
        self.assertEqual('main_cachebust', got['mode'])
        self.assertIsNone(got['sha'])
        self.assertEqual('unknown', got['freshness'])
        self.assertIn('403', got['why'])

    def test_a_pinned_read_that_moved_exits_0(self):
        lane_read.latest_sha = lambda path: ('a' * 40, None)
        lane_read.get = lambda url, timeout=45: b'{"updated_at": "2026-12-18T02:00:00Z"}'
        self.assertEqual(0, lane_read.main(['match_channels.json', '--judge', '--newer-than', '2026-12-18T01:00:00Z']))

    def test_a_pinned_read_that_did_not_move_exits_1(self):
        lane_read.latest_sha = lambda path: ('a' * 40, None)
        lane_read.get = lambda url, timeout=45: b'{"updated_at": "2026-12-18T00:00:00Z"}'
        self.assertEqual(1, lane_read.main(['match_channels.json', '--judge', '--newer-than', '2026-12-18T01:00:00Z']))

    def test_a_download_that_fails_is_unknown_not_an_error_to_swallow(self):
        lane_read.latest_sha = lambda path: ('a' * 40, None)

        def boom(url, timeout=45):
            raise OSError('connection reset')
        lane_read.get = boom
        got = lane_read.read('match_channels.json')
        self.assertEqual('unknown', got['freshness'])
        self.assertIn('download failed', got['error'])


if __name__ == '__main__':
    unittest.main()
