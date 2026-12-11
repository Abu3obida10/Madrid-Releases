"""A hand-written file is declared with its reason, not only its name.

Owner 2026-12-12 (parent): `files_read_without_writer.HAND_WRITTEN` was a set of three names - `limits.json`,
`lineup_alias_evidence.json`, `served_readers_evidence.json` - so "declared" answered *which* files and never *why*,
and a reader could not tell a decision from a gap. The parent's rule for these three was "either a workflow writes it,
or it is recorded as hand-written **with the reason**".

Each of the three is read by a lane in guards.yml, and the reason here names the lane that judges it, so the record
answers both questions a reader has: who keeps this, and what stops it going stale.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import files_read_without_writer as tool  # noqa: E402


class TheHandWrittenRegistry(unittest.TestCase):

    def test_it_is_a_registry_and_not_a_set(self):
        self.assertIsInstance(tool.HAND_WRITTEN, dict,
                              'a set can hold the name and not the reason; the reason is the point')

    def test_every_name_carries_a_reason(self):
        self.assertTrue(tool.HAND_WRITTEN, 'the registry is empty, so this test judged nothing')
        for name, why in tool.HAND_WRITTEN.items():
            with self.subTest(file=name):
                self.assertIsInstance(why, str)
                self.assertGreater(len(why.strip()), 40, '%s is declared without a reason a reader can use' % name)

    def test_every_reason_names_what_judges_it(self):
        """A hand-kept file that nothing judges is the shape the parent called out, so the reason has to say who does."""
        for name, why in tool.HAND_WRITTEN.items():
            with self.subTest(file=name):
                self.assertIn('.py', why, '%s does not name the script that judges it' % name)

    def test_the_declared_files_are_the_ones_the_scan_finds(self):
        found, _ = tool.scan(ROOT)
        for name in tool.HAND_WRITTEN:
            with self.subTest(file=name):
                self.assertIn(name, found, '%s is declared hand-written and no script reads it any more' % name)


if __name__ == '__main__':
    unittest.main()
