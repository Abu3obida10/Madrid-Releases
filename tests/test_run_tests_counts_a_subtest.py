"""The harness counts a failed subtest as a failure, and says which one broke.

Owner 2026-12-10 (parent): unittest's own addSubTest appends a failing subtest to the result without calling
addFailure, so a harness that overrides only addFailure prints `N passed, 0 failed` while subtests are red.
This runs scripts/run_tests.py on a synthetic module and reads what it printed.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNER = os.path.join(ROOT, 'scripts', 'run_tests.py')

FAILING = '''\
import unittest


class ThreeSides(unittest.TestCase):
    def test_every_side_is_read(self):
        for side in ('home', 'away', 'neither'):
            with self.subTest(side=side):
                self.assertNotEqual(side, 'away')
'''

PASSING = '''\
import unittest


class ThreeSides(unittest.TestCase):
    def test_every_side_is_read(self):
        for side in ('home', 'away', 'neither'):
            with self.subTest(side=side):
                self.assertNotEqual(side, 'drawn')
'''


class TheHarnessCountsASubtest(unittest.TestCase):
    def run_runner(self, source):
        work = tempfile.mkdtemp(prefix='run-tests-subtest-')
        self.addCleanup(shutil.rmtree, work, True)
        with open(os.path.join(work, 'synthetic_subtest_case.py'), 'w', encoding='utf-8') as fh:
            fh.write(source)
        env = dict(os.environ, PYTHONPATH=work)
        return subprocess.run([sys.executable, RUNNER, 'synthetic_subtest_case'],
                              cwd=work, env=env, capture_output=True, text=True)

    def test_a_failed_subtest_is_a_failure_and_is_named(self):
        out = self.run_runner(FAILING)
        text = out.stdout + out.stderr
        self.assertNotEqual(out.returncode, 0, text)
        self.assertIn('subtests: 1 failed', text)
        self.assertIn("(side='away')", text)
        self.assertNotIn('1 passed', text)

    def test_a_passing_subtest_run_stays_green(self):
        out = self.run_runner(PASSING)
        text = out.stdout + out.stderr
        self.assertEqual(out.returncode, 0, text)
        self.assertIn('subtests: 0 failed', text)
        self.assertIn('1 passed', text)
