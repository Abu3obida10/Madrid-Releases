#!/usr/bin/env python3
"""The guard that caught the 23,620-character block, pinned by the shape that broke it."""
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import guard_a_run_block_fits_githubs_limit as g  # noqa: E402


def workflow(step_body):
    return ('name: t\non:\n  push:\njobs:\n  a:\n    runs-on: ubuntu-latest\n    steps:\n      - name: s\n'
            '        run: |\n' + ''.join('          %s\n' % line for line in step_body.split('\n')))


class T(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.tmp, '.github', 'workflows'))

    def write(self, name, text):
        with open(os.path.join(self.tmp, '.github', 'workflows', name), 'w', encoding='utf-8') as fh:
            fh.write(text)

    def test_a_block_over_the_limit_with_an_expression_is_red(self):
        self.write('big.yml', workflow('echo "${{ github.ref }}"\n' + '#' + 'x' * 21000))
        self.assertEqual(len(g.check(self.tmp)), 1)

    def test_the_same_block_without_an_expression_is_not_red(self):
        self.write('big.yml', workflow('#' + 'x' * 21000))
        self.assertEqual(len(g.check(self.tmp)), 0)

    def test_a_small_block_that_holds_an_expression_is_green(self):
        self.write('small.yml', workflow('echo "${{ github.ref }}"'))
        self.assertEqual(len(g.check(self.tmp)), 0)

    def test_the_block_is_measured_to_its_own_end_and_not_the_next_step(self):
        two = workflow('echo "${{ github.ref }}"') + '      - name: second\n        run: |\n          echo hi\n'
        self.write('two.yml', two)
        self.assertEqual(len(g.blocks(os.path.join(self.tmp, '.github', 'workflows', 'two.yml'))), 2)

    def test_the_repo_is_green(self):
        out = subprocess.run([sys.executable, os.path.join(ROOT, 'scripts', 'guard_a_run_block_fits_githubs_limit.py')],
                             capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)


if __name__ == '__main__':
    unittest.main()
