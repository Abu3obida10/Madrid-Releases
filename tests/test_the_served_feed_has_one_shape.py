#!/usr/bin/env python3
"""One file, one shape: every writer of match_center.json asks feed_stamp which feeds are compact.

Owner 2026-12-18 (parent 03:06). Measured on the published commits: match_center.json was 16,914,657 bytes on the
commit the commentator lane wrote and 13,709,224 on the next centre commit, with identical content both times -
3,248,595 bytes of indentation, and the two writers took turns. `feed_stamp.save_feed` has written the served feeds
compact since 2026-12-13; `publish_guard.write_json` wrote every file with indent=1.
"""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import publish_guard as g  # noqa: E402


class OneShape(unittest.TestCase):
    def test_the_served_feed_is_written_compact(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'match_center.json')
            g.write_json(path, {'schema': 1, 'matches': [{'match_key': 'K', 'updated_at': '2026-12-18T00:00:00Z'}]})
            with open(path, encoding='utf-8') as f:
                text = f.read()
            self.assertEqual(1, len(text.rstrip('\n').split('\n')), 'the served feed was written with indentation')
            self.assertEqual('K', json.loads(text)['matches'][0]['match_key'])

    def test_another_feed_keeps_its_indentation(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'match_h2h.json')
            g.write_json(path, {'schema': 1, 'fixtures': []})
            with open(path, encoding='utf-8') as f:
                self.assertGreater(len(f.read().rstrip('\n').split('\n')), 1)


if __name__ == '__main__':
    unittest.main()
