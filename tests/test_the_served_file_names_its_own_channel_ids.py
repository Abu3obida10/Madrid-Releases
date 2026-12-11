"""The served channels file answers 200, parses, clears its floor - and can still carry a field no pass ever filled.

Pipeline parent 2026-12-11: the id repair inside `channel_merge.collapse_one_row_per_channel` runs on the visible
rows only, and 245 of 1051 published rows carried fields no pass touched. Three named «المغربية الرياضية» with no
channel id while the registry held it under the same folded name. The fill pass closes that on the next cycle, and
this guard is what proves the cycle did it: it reads what was SERVED, because the committed file is only rebuilt by a
run that comes after the push, and an assertion against it is red exactly when the code is right.
"""
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'scripts'))

import check_served as CS  # noqa: E402

REGISTRY = {'channels': [{'channel_id': 'arryadia', 'channel_ar': 'المغربية الرياضية', 'aliases_ar': []}]}


def serve(channels, registry=REGISTRY, registry_status=200):
    def fetch(url):
        if url.endswith('channels_frequencies.json'):
            return (registry_status, 'application/json', json.dumps(registry).encode('utf-8'))
        if url.endswith('match_channels.json'):
            return (200, 'application/json', json.dumps(channels).encode('utf-8'))
        return (404, 'application/json', b'{"ok":false,"error":"unknown_file"}')
    return fetch


def channels(entries, scope='hidden'):
    return {'matches': [{'match_key': '2026-12-11|18:00|ys:102042|ys:102044', 'scope': scope,
                         'broadcasts': entries}]}


class TheServedFileNamesItsOwnChannels(unittest.TestCase):
    def setUp(self):
        self._real = CS.fetch

    def tearDown(self):
        CS.fetch = self._real

    def test_a_row_that_names_a_registry_channel_and_carries_no_id_is_named(self):
        CS.fetch = serve(channels([{'channel': 'المغربية الرياضية', 'channel_id': None}]))
        bad = CS.unlabelled_channel_rows('http://served/')
        self.assertEqual(len(bad), 1)
        self.assertIn('arryadia', bad[0])
        self.assertIn('2026-12-11|18:00|ys:102042|ys:102044', bad[0])

    def test_a_row_that_carries_its_id_is_silent(self):
        CS.fetch = serve(channels([{'channel': 'المغربية الرياضية', 'channel_id': 'arryadia'}]))
        self.assertEqual(CS.unlabelled_channel_rows('http://served/'), [])

    def test_a_null_that_records_its_reason_is_not_a_gap(self):
        CS.fetch = serve(channels([{'channel': 'المغربية الرياضية', 'channel_id': None,
                                    'channel_id_state': 'the label names the platform, not this channel'}]))
        self.assertEqual(CS.unlabelled_channel_rows('http://served/'), [])

    def test_a_name_the_registry_does_not_hold_is_not_guessed(self):
        CS.fetch = serve(channels([{'channel': 'قناة مش موجودة', 'channel_id': None}]))
        self.assertEqual(CS.unlabelled_channel_rows('http://served/'), [])

    def test_a_registry_that_does_not_answer_is_a_failure_and_not_a_pass(self):
        CS.fetch = serve(channels([{'channel': 'المغربية الرياضية', 'channel_id': None}]), registry_status=503)
        bad = CS.unlabelled_channel_rows('http://served/')
        self.assertEqual(len(bad), 1)
        self.assertIn('could not read', bad[0])


if __name__ == '__main__':
    unittest.main()
