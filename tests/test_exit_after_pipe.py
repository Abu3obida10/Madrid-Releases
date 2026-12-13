#!/usr/bin/env python3
"""`cmd | tail; echo $?` reads tail's exit code, not cmd's - so a guard that fails looks like a guard that passed.

2026-12-13 (parent): a working guard was reported as switched off because it was measured through a pipe. The
measurement was wrong and the guard was fine, and a false alarm about a guard costs the same trust as a missed one.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, 'scripts'))

import exit_after_pipe as P  # noqa: E402


class TheShape(unittest.TestCase):
    def test_a_question_mark_after_a_pipe_is_caught(self):
        self.assertIsNotNone(P.offending_line('python3 guard.py | tail -3; echo "exit=$?"'))

    def test_a_logical_or_is_not_a_pipe(self):
        self.assertIsNone(P.offending_line('python3 guard.py || echo "exit=$?"'))

    def test_a_question_mark_with_no_pipe_is_fine(self):
        self.assertIsNone(P.offending_line('python3 guard.py; echo "exit=$?"'))

    def test_a_pipe_with_no_question_mark_is_fine(self):
        self.assertIsNone(P.offending_line('python3 guard.py | tail -3'))

    def test_a_comment_is_not_a_hit(self):
        self.assertIsNone(P.offending_line('  # never do: cmd | tail; echo $?'))

    def test_the_repository_has_none(self):
        rows = P.scan(P._shell_files())
        self.assertEqual(rows, [], 'a $? after a pipe: %r' % (rows[:3],))


if __name__ == '__main__':
    unittest.main()
