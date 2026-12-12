"""A shared module means the tests that reach it, not all 840.

Parent 2026-12-12: the whole suite runs `build_match_center` 22 times, about two minutes, and every push touching
`scripts/feed_stamp.py` paid it. These tests pin the replacement: the selection is reachable, it is smaller than the
whole suite, an unclaimed path widens it back to everything, and no test module is unreachable - a map that cannot
name a test is a map that silently drops it.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import tests_for_paths as tfp  # noqa: E402


class Selection(unittest.TestCase):
    def test_a_shared_module_selects_some_but_not_all(self):
        chosen, unclaimed = tfp.select(['scripts/feed_stamp.py'])
        self.assertFalse(unclaimed)
        self.assertTrue(chosen, 'nothing reaches scripts/feed_stamp.py')
        self.assertLess(len(chosen), len(tfp.modules()), 'the selection is the whole suite, so nothing was chosen')

    def test_a_path_nothing_claims_widens_to_the_whole_suite(self):
        # built at runtime: a literal here would be a name this very test file carries, and the rule that claims a
        # path by the tests that name it would claim this one too
        path = 'data/' + 'nobody' + '-claims-' + 'this' + '.json'
        chosen, unclaimed = tfp.select([path])
        self.assertEqual(unclaimed, [path])
        self.assertEqual(len(chosen), len(tfp.modules()))

    def test_every_test_module_is_reachable(self):
        """A test nothing can select is a test the gate will never run for the change that breaks it."""
        for module in tfp.modules():
            path = 'tests/%s.py' % module.split('.', 1)[1]
            chosen, _ = tfp.select([path])
            self.assertIn(module, chosen, '%s is not reachable from its own path' % module)

    def test_the_push_guard_uses_the_selection(self):
        with open(os.path.join(ROOT, 'scripts', 'push.sh'), encoding='utf-8') as fh:
            text = fh.read()
        self.assertIn('scripts/tests_for_paths.py', text)
        self.assertNotIn('SUITE_CMD="$FULL_SUITE_CMD"', text)


if __name__ == '__main__':
    unittest.main()
