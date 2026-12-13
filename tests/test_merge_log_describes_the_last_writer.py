#!/usr/bin/env python3
"""A merge log written in the middle of a lane describes the middle of the lane.

2026-12-13 (parent): the channels lane passed its own commit check on the cycles where nothing was bought and
refused it on the cycles where something was, because the log's sha was taken at `channel_merge` and three later
steps wrote the file again. A guard that is green on the empty days and red on the working days is not a guard.
"""
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, 'scripts'))

import merge_log_describes_the_last_writer as M  # noqa: E402


def _pair(tmp, log_sha, channels):
    log = os.path.join(tmp, 'channel_merge_log.json')
    f = os.path.join(tmp, 'match_channels.json')
    with open(log, 'w', encoding='utf-8') as fh:
        json.dump({'schema': 'channel-merge/1', 'describes_sha256': log_sha}, fh)
    with open(f, 'w', encoding='utf-8') as fh:
        json.dump({'updated_at': '2026-12-13T10:00:00Z', 'channels': channels}, fh)
    return log, f


class TheLastWriter(unittest.TestCase):
    def test_the_log_is_pointed_at_the_file_on_disk(self):
        with tempfile.TemporaryDirectory() as tmp:
            log, f = _pair(tmp, 'a' * 64, [{'id': 1}])
            changes = M.restamp(log, f, after='apply_kickoff_contract', now='2026-12-13T10:00:01Z')
            self.assertIn('describes_sha256', changes)
            doc = json.load(open(log, encoding='utf-8'))
            import hashlib
            self.assertEqual(doc['describes_sha256'],
                             hashlib.sha256(open(f, 'rb').read()).hexdigest())
            self.assertEqual(doc['restamped_from'], 'a' * 64)
            self.assertEqual(doc['restamped_after'], 'apply_kickoff_contract')

    def test_a_log_that_already_matches_is_left_alone(self):
        with tempfile.TemporaryDirectory() as tmp:
            import hashlib
            f0 = os.path.join(tmp, 'match_channels.json')
            with open(f0, 'w', encoding='utf-8') as fh:
                json.dump({'channels': [{'id': 1}]}, fh)
            sha = hashlib.sha256(open(f0, 'rb').read()).hexdigest()
            log, f = _pair(tmp, sha, [{'id': 1}])
            # the helper rewrote the file, so recompute the sha of what it wrote
            sha = hashlib.sha256(open(f, 'rb').read()).hexdigest()
            with open(log, 'w', encoding='utf-8') as fh:
                json.dump({'describes_sha256': sha, 'describes_matches': 1,
                           'describes_updated_at': '2026-12-13T10:00:00Z'}, fh)
            self.assertEqual(M.restamp(log, f), {})

    def test_the_row_count_follows_the_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            log, f = _pair(tmp, 'a' * 64, [{'id': 1}, {'id': 2}, {'id': 3}])
            changes = M.restamp(log, f)
            self.assertEqual(changes.get('describes_matches'), 3)

    def test_a_missing_file_is_a_refusal_not_a_silent_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            log, _ = _pair(tmp, 'a' * 64, [])
            self.assertEqual(M.main(['--log', log, '--file', os.path.join(tmp, 'nope.json'), '--write']), 1)


if __name__ == '__main__':
    unittest.main()
