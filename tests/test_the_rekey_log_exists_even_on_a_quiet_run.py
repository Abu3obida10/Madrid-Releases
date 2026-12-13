#!/usr/bin/env python3
"""A run with nothing to rekey still writes its log, so a missing log means the writer never ran.

2026-12-13: refresh-match-details run 49139517897 died at 17:33:34Z on
`fatal: pathspec 'pipeline/rekey_details_log.json' did not match any files`. The lane stages that path and the
writer returned before creating it whenever there was nothing to move, so the file's absence meant two things at
once - "nothing to rekey" and "the writer never ran". It now writes the empty run.
"""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import rekey_orphan_match_details as R  # noqa: E402


class TheLogIsWrittenEitherWay(unittest.TestCase):
    def test_write_log_creates_the_file_and_keeps_the_run(self):
        with tempfile.TemporaryDirectory() as root:
            path = R.write_log(root, {'at': '2026-12-13T17:00:00Z', 'moved': [], 'blocked': False,
                                      'counts': {'orphan': 0, 'moved': 0, 'unplaced': 0, 'swapped': 0}})
            self.assertTrue(os.path.exists(path))
            doc = json.load(open(path, encoding='utf-8'))
            self.assertEqual(doc['schema'], 'rekey-details-log/1')
            self.assertEqual(len(doc['runs']), 1)
            self.assertEqual(doc['runs'][0]['moved'], [])

    def test_the_quiet_path_writes_before_returning(self):
        src = open(os.path.join(ROOT, 'scripts', 'rekey_orphan_match_details.py'), encoding='utf-8').read()
        i = src.find("if not result['moves']:")
        self.assertGreater(i, 0)
        block = src[i:i + 1200]
        self.assertIn('write_log(a.root', block, 'the quiet path must write the log before it returns')


if __name__ == '__main__':
    unittest.main()
