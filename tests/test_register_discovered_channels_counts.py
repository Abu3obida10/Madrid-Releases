#!/usr/bin/env python3
"""A row added to the registry is a row the counters count, in the same write.

Owner 2026-12-16 (parent): the served `channels_frequencies.json` carried 371 rows with `counts.channels` 360 at
01:26Z. The block was right at 21:51Z (360 rows, 360 counted, written by the KingOfSat lane); this script then
added ten rows at 00:09Z and one at 01:24Z and never recounted, so the file published a number that described a
file it no longer was.

Run: python3 -m unittest tests.test_register_discovered_channels_counts -v
"""
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, 'scripts'))

import register_discovered_channels as R  # noqa: E402


class TheCountersCountTheRows(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix='discovered-')
        self.registry = os.path.join(self.dir, 'channels_frequencies.json')
        self.layer = os.path.join(self.dir, 'channel_listing_layer.json')
        with open(self.registry, 'w', encoding='utf-8') as fh:
            json.dump({'schema': 1, 'counts': {'channels': 1, 'lines': 0, 'with_frequency': 0},
                       'channels': [{'channel_id': 'known1', 'channel_ar': 'قناة معروفة', 'kind': 'tv',
                                     'satellites': []}]}, fh, ensure_ascii=False)
        with open(self.layer, 'w', encoding='utf-8') as fh:
            json.dump({'matches': [{'match_key': 'a', 'channels': [
                {'name': 'قناة جديدة'}, {'name': 'قناة معروفة'}]}]}, fh, ensure_ascii=False)

    def run_writer(self):
        argv = sys.argv
        sys.argv = ['register_discovered_channels.py', '--write', '--json',
                    '--registry', self.registry, '--layer', self.layer]
        try:
            R.main()
        finally:
            sys.argv = argv
        with open(self.registry, encoding='utf-8') as fh:
            return json.load(fh)

    def test_a_new_row_moves_the_counter_with_it(self):
        doc = self.run_writer()
        self.assertEqual(2, len(doc['channels']))
        self.assertEqual(2, doc['counts']['channels'], 'the counter still describes the file it was written over')

    def test_the_other_counters_are_recomputed_too(self):
        doc = self.run_writer()
        self.assertEqual(sum(len(c.get('satellites') or []) for c in doc['channels']), doc['counts']['lines'])
        self.assertEqual(sum(1 for c in doc['channels'] if c.get('satellites')), doc['counts']['with_frequency'])

    def test_a_run_that_adds_nothing_leaves_the_block_alone(self):
        with open(self.layer, 'w', encoding='utf-8') as fh:
            json.dump({'matches': [{'match_key': 'a', 'channels': [{'name': 'قناة معروفة'}]}]}, fh, ensure_ascii=False)
        doc = self.run_writer()
        self.assertEqual(1, len(doc['channels']))
        self.assertEqual(1, doc['counts']['channels'])


if __name__ == '__main__':
    unittest.main()
