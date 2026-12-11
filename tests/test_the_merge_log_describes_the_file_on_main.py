"""A merge cycle that says it changed the file must have landed the file it describes.

Owner 2026-12-11 (parent): the 06:24 cycle wrote match_channels.json, logged that it wrote it, and the log reached
main while the file did not - and nothing noticed, because that cycle reported `changes: 0`, so a log describing a
file that never landed looked exactly like a log describing one that did.

The rule is narrower than "the shas must be equal": a cycle with `changes: 0` may describe a file that has since
moved on (a later writer legitimately produces a different file), and a cycle with `changes: 1` or more may not.

This is a test rather than a promise because "the log and the file agree" is otherwise a state nobody looks at, and
a state nobody looks at is never wrong.
"""
import hashlib
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import channel_merge_log_agrees as C  # noqa: E402

FILE = json.dumps({'updated': '2026-12-11T09:56:27Z', 'matches': []}, sort_keys=True).encode('utf-8')
SHA = hashlib.sha256(FILE).hexdigest()
OTHER = 'f' * 64


def log(described, changes):
    return {'run_at': '2026-12-11T09:20:47Z', 'describes_sha256': described, 'counts': {'changes': changes}}


class TheMergeLogDescribesTheFile(unittest.TestCase):
    def test_a_cycle_that_changed_nothing_may_describe_an_older_file(self):
        ok, msg = C.check(FILE, log(OTHER, 0))
        self.assertTrue(ok, msg)

    def test_a_cycle_that_changed_the_file_and_landed_it_is_fine(self):
        ok, msg = C.check(FILE, log(SHA, 3))
        self.assertTrue(ok, msg)

    def test_a_cycle_that_changed_the_file_and_did_not_land_it_fails_with_both_shas(self):
        ok, msg = C.check(FILE, log(OTHER, 1))
        self.assertFalse(ok)
        self.assertIn(OTHER, msg)
        self.assertIn(SHA, msg)
        self.assertIn('did not land', msg)

    def test_one_change_is_enough(self):
        ok, _ = C.check(FILE, log(OTHER, 1))
        self.assertFalse(ok)

    def test_a_log_with_no_sha_has_nothing_to_prove(self):
        ok, msg = C.check(FILE, {'run_at': '2026-12-11T09:20:47Z', 'counts': {'changes': 2}})
        self.assertTrue(ok, msg)
        self.assertIn('names no sha', msg)


if __name__ == '__main__':
    unittest.main()
