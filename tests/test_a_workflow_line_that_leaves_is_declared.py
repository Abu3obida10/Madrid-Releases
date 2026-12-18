"""A workflow edited from a stale base deletes work silently; the push refuses it unless the message says so.

Owner via main 2026-12-18 09:11 EET: two lines the centre lane added at 06:55Z left refresh-match-details.yml and
guards.yml inside a commit of mine that was written from an older base, the 07:04Z details cycle ran without them and
124 ban markers came back. The lesson is not "be careful" - it is that the deletion has to be named.
"""
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, 'scripts', 'guard_workflow_lines_not_removed.py')


def git(repo, *args):
    return subprocess.run(['git'] + list(args), cwd=repo, capture_output=True, text=True)


class AWorkflowLineThatLeavesIsDeclared(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        git(self.tmp, 'init', '-q', '-b', 'main')
        git(self.tmp, 'config', 'user.email', 'a@b')
        git(self.tmp, 'config', 'user.name', 'a')
        os.makedirs(os.path.join(self.tmp, '.github', 'workflows'))
        self.wf = os.path.join(self.tmp, '.github', 'workflows', 'lane.yml')
        self.write('name: lane\njobs:\n  a:\n    steps:\n      - run: echo keep\n      - run: echo centre\n')
        git(self.tmp, 'add', '-A')
        git(self.tmp, 'commit', '-q', '-m', 'base')

    def write(self, text):
        with open(self.wf, 'w') as fh:
            fh.write(text)

    def run_guard(self):
        return subprocess.run([sys.executable, SCRIPT, '--base', 'HEAD'], cwd=self.tmp, capture_output=True, text=True)

    def test_a_line_that_leaves_undeclared_is_refused_and_named(self):
        self.write('name: lane\njobs:\n  a:\n    steps:\n      - run: echo keep\n')
        out = self.run_guard()
        self.assertEqual(1, out.returncode, out.stdout + out.stderr)
        self.assertIn('echo centre', out.stdout)

    def test_the_same_removal_passes_when_the_message_declares_it(self):
        self.write('name: lane\njobs:\n  a:\n    steps:\n      - run: echo keep\n')
        git(self.tmp, 'add', '-A')
        git(self.tmp, 'commit', '-q', '-m', 'lane: the centre step moves\n\nremoved: .github/workflows/lane.yml: - run: echo centre')
        out = self.run_guard()
        self.assertEqual(0, out.returncode, out.stdout + out.stderr)

    def test_adding_a_line_is_not_a_removal(self):
        self.write('name: lane\njobs:\n  a:\n    steps:\n      - run: echo keep\n      - run: echo centre\n      - run: echo new\n')
        out = self.run_guard()
        self.assertEqual(0, out.returncode, out.stdout + out.stderr)


if __name__ == '__main__':
    unittest.main()
