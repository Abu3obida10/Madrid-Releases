#!/usr/bin/env python3
"""One module's `sys.path` edit does not reach the module collected after it.

parent instructed, 2026-12-17: the suite collected every module in one process, so a module that appended a
directory to `sys.path` at import time kept it for everything collected afterwards. A later module then imported a
different copy of the same name and measured different behaviour, and what came out was an ordinary
`AssertionError` - or a `ModuleNotFoundError` that read like a missing module. Measured on the 1224-module suite:
`channel_display`, `feed_stamp`, `name_script` and `score_corrections` were reported as not found, and each of
those modules passes when it is collected alone.
"""
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import run_tests as R  # noqa: E402

MOVES = 'a_module_that_moves_the_path'


class ThePathIsPutBack(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        with open(os.path.join(self.dir, MOVES + '.py'), 'w', encoding='utf-8') as f:
            f.write('import sys\n'
                    'RAN = True\n'
                    'sys.path.append("/tmp/this-directory-must-not-outlive-this-module")\n')
        sys.path.insert(0, self.dir)
        self.before = list(sys.path)

    def tearDown(self):
        while self.dir in sys.path:
            sys.path.remove(self.dir)
        shutil.rmtree(self.dir, ignore_errors=True)
        sys.modules.pop(MOVES, None)

    def test_the_path_the_next_module_sees_is_the_one_before_it(self):
        R.collect_without_moving_the_path(unittest.TestLoader(), MOVES)
        self.assertEqual(self.before, sys.path)

    def test_the_module_really_ran_and_really_moved_it(self):
        # a guard that would pass because the module never ran is not a guard
        R.collect_without_moving_the_path(unittest.TestLoader(), MOVES)
        self.assertTrue(getattr(sys.modules[MOVES], 'RAN', False), 'the module did not run at all')


if __name__ == '__main__':
    unittest.main()
