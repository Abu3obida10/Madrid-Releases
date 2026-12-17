#!/usr/bin/env python3
"""The declaration a lane writes for the rows it drops, tested against the guard that reads it.

The defect this pins: `refresh-commentators` refused its own push 92 times over, because a working set drops the
fixtures that have been played and nothing said so. A declaration the guard cannot parse is the same as none, so the
test does not stop at the string: it feeds the line back through `guard_content_not_lost.removal_allowance`.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import declare_the_rows_this_commit_removes as declare  # noqa: E402
import guard_content_not_lost as guard  # noqa: E402


class T(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.path = 'pipeline/commentator_fill.json'
        os.makedirs(os.path.join(self.tmp, 'pipeline'))
        self.run_git('init', '-q')
        self.run_git('config', 'user.email', 't@t')
        self.run_git('config', 'user.name', 't')

    def run_git(self, *args):
        return subprocess.run(['git'] + list(args), cwd=self.tmp, capture_output=True, text=True)

    def write(self, rows):
        with open(os.path.join(self.tmp, self.path), 'w', encoding='utf-8') as fh:
            json.dump({'rows': rows}, fh)

    def row(self, key):
        return {'match_key': key, 'commentator_ar': 'x'}

    def commit_base(self, rows):
        self.write(rows)
        self.run_git('add', '-A')
        self.run_git('commit', '-qm', 'base')

    def test_a_row_that_left_is_named_and_the_guard_reads_the_line(self):
        self.commit_base([self.row('a|1'), self.row('b|2'), self.row('c|3')])
        self.write([self.row('a|1')])
        full = os.path.join(self.tmp, self.path)
        out = declare.line(full, 'HEAD')
        self.assertTrue(out.startswith('removed: ' + full + ' '), out)
        allowed = guard.removal_allowance(out)
        self.assertEqual(sorted(allowed[full]), ['match_key=b|2', 'match_key=c|3'])

    def test_the_lane_passes_the_path_the_commit_touches(self):
        self.commit_base([self.row('a|1'), self.row('b|2')])
        self.write([self.row('a|1')])
        here = os.getcwd()
        os.chdir(self.tmp)
        try:
            out = declare.line(self.path, 'HEAD')
        finally:
            os.chdir(here)
        self.assertTrue(out.startswith('removed: ' + self.path + ' '), out)

    def test_nothing_removed_prints_nothing(self):
        self.commit_base([self.row('a|1')])
        self.write([self.row('a|1')])
        self.assertEqual(declare.line(os.path.join(self.tmp, self.path), 'HEAD'), '')

    def test_a_row_that_appears_is_not_a_removal(self):
        self.commit_base([self.row('a|1')])
        self.write([self.row('a|1'), self.row('z|9')])
        self.assertEqual(declare.line(os.path.join(self.tmp, self.path), 'HEAD'), '')

    def test_the_identity_is_the_guards_own_and_not_a_second_spelling(self):
        self.commit_base([self.row('2026-12-14|17:30|ys:8524|ys:10233')])
        self.write([])
        out = declare.line(os.path.join(self.tmp, self.path), 'HEAD')
        self.assertIn('match_key=2026-12-14|17:30|ys:8524|ys:10233', out)

    def test_a_line_with_no_key_allows_nothing(self):
        self.assertEqual(guard.removal_allowance('removed: pipeline/commentator_fill.json'), {})


if __name__ == '__main__':
    unittest.main()
