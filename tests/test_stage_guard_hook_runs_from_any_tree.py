#!/usr/bin/env python3
"""The pre-commit hook carries the guard's absolute path, so a commit in any tree can run it.

2026-12-12 22:12 (parent): refresh-match-table failed runs 1247 and 1249 six push attempts in a row with
    AssertionError: 1 != 0 : python3: can't open file '/tmp/tmpXXXX/scripts/stage_guard.py'
The hook was written as `exec python3 scripts/stage_guard.py --check` - a path relative to whatever tree the commit
happens in - so in a temporary repository without a scripts/ directory every commit died. The proof below is the
one the parent asked for: a temporary repo, the hook installed, and a commit that has to get past the interpreter.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
GUARD = os.path.join(ROOT, 'scripts', 'stage_guard.py')


class TheHookRunsFromAnyTree(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)
        self.git('init', '-q', '-b', 'main')
        self.git('config', 'user.name', 't')
        self.git('config', 'user.email', 't@example.com')
        with open(os.path.join(self.d, 'a.json'), 'w') as fh:
            json.dump({'v': 1}, fh)
        self.git('add', '-A')
        self.git('commit', '-qm', 'base')

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def git(self, *args):
        return subprocess.run(('git',) + args, cwd=self.d, capture_output=True, text=True)

    def test_the_hook_names_the_guard_by_its_absolute_path(self):
        subprocess.run([sys.executable, GUARD, '--snapshot'], cwd=self.d, capture_output=True, text=True)
        hook = os.path.join(self.d, '.git', 'hooks', 'pre-commit')
        self.assertTrue(os.path.exists(hook), 'the guard installs its hook on a snapshot')
        body = open(hook).read()
        self.assertIn(GUARD, body, 'the hook must name the guard by an absolute path, not scripts/stage_guard.py')
        self.assertNotIn('python3 scripts/stage_guard.py', body)

    def test_a_commit_in_a_tree_without_scripts_does_not_die_on_the_interpreter(self):
        subprocess.run([sys.executable, GUARD, '--snapshot'], cwd=self.d, capture_output=True, text=True)
        with open(os.path.join(self.d, 'a.json'), 'w') as fh:
            json.dump({'v': 2}, fh)
        self.git('add', '-A')
        r = self.git('commit', '-qm', 'change')
        self.assertNotIn("can't open file", r.stdout + r.stderr,
                         'the hook could not even find the guard: %s' % (r.stdout + r.stderr))


if __name__ == '__main__':
    unittest.main()
