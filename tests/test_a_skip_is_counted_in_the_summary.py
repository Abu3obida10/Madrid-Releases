"""A skipped test is not a pass, and the run says so in the line a reader actually looks at.

Pipeline parent 2026-12-11: the harness counted a skip as a pass, so `N passed` covered tests that judged nothing
on that run. One test here waits on a cycle and says why; if that wait only appeared in verbose output, nobody would
ever see it. This runs scripts/run_tests.py on a synthetic module and reads the summary line and the skip line.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNER = os.path.join(ROOT, 'scripts', 'run_tests.py')

MIXED = '''\
import unittest


class Waits(unittest.TestCase):
    def test_the_wait(self):
        self.skipTest('waiting for 3 rows to be filled: it asserts 0 rows when they land')

    def test_a_silent_wait(self):
        raise unittest.SkipTest()

    def test_a_pass(self):
        self.assertTrue(True)
'''


class ASkipIsNotAPass(unittest.TestCase):
    def run_runner(self, source):
        work = tempfile.mkdtemp(prefix='run-tests-skip-')
        self.addCleanup(shutil.rmtree, work, True)
        with open(os.path.join(work, 'synthetic_skip_case.py'), 'w', encoding='utf-8') as fh:
            fh.write(source)
        env = dict(os.environ, PYTHONPATH=work)
        return subprocess.run([sys.executable, RUNNER, 'synthetic_skip_case'],
                              cwd=work, env=env, capture_output=True, text=True)

    def test_the_summary_line_carries_the_skip_count(self):
        out = self.run_runner(MIXED)
        text = out.stdout + out.stderr
        self.assertEqual(out.returncode, 0, text)
        self.assertIn('tests: 1 passed, 2 skipped, 0 failed, 0 errors', text)
        self.assertNotIn('3 passed', text)

    def test_every_skip_prints_its_reason(self):
        out = self.run_runner(MIXED)
        text = out.stdout + out.stderr
        self.assertIn('waiting for 3 rows to be filled: it asserts 0 rows when they land', text)
        self.assertIn('no reason given', text)


if __name__ == '__main__':
    unittest.main()
