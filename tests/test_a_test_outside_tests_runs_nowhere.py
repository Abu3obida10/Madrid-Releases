#!/usr/bin/env python3
"""A test module under `scripts/tests/` runs nowhere, and its absence is not a rule.

2026-12-17: twelve test modules had been moved out of `scripts/tests/` into `tests/`, and the directory was gone. The
move is the fix; the guard is what keeps it fixed. `scripts/tests_for_paths.py` reads `tests/` and nothing else, so a
module left behind under `scripts/tests/` is collected by neither the runner nor the path gate - a test that passes
and runs nowhere, which is worse than no test.
"""
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import guard_callers  # noqa: E402


class T(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def test_no_stray_directory_is_a_finding_free_repo(self):
        self.assertEqual(guard_callers.stray_tests(self.tmp), [])

    def test_an_empty_directory_is_not_a_finding(self):
        os.makedirs(os.path.join(self.tmp, 'scripts', 'tests'))
        self.assertEqual(guard_callers.stray_tests(self.tmp), [])

    def test_a_test_module_there_is_a_finding_that_names_it(self):
        os.makedirs(os.path.join(self.tmp, 'scripts', 'tests'))
        open(os.path.join(self.tmp, 'scripts', 'tests', 'test_left_behind.py'), 'w').close()
        found = guard_callers.stray_tests(self.tmp)
        self.assertEqual(len(found), 1)
        self.assertIn('test_left_behind.py', found[0])
        self.assertIn('runs nowhere', found[0])

    def test_this_repo_is_clean(self):
        self.assertEqual(guard_callers.stray_tests(ROOT), [])


if __name__ == '__main__':
    unittest.main()
