"""The push guard: a failing suite must stop the push, and the guard must have been seen to fail.

Owner 2026-12-07 (parent): a red suite reached main twice because the push decision came from a grep of the test
output rather than from the test process. This test feeds the guard a suite that fails on purpose and asserts two
things at once: the script exits non-zero, and the push command never runs.
"""
import os
import stat
import subprocess
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, 'scripts', 'push.sh')


def run(**env):
    e = dict(os.environ)
    e.update(env)
    return subprocess.run(['bash', SCRIPT], cwd=ROOT, env=e, capture_output=True, text=True)


class PushGuard(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.marker = os.path.join(self.dir, 'pushed')

    def test_a_failing_suite_stops_the_push(self):
        r = run(SUITE_CMD='echo "FAILED (failures=1)"; exit 1',
                GATE_CMD='true', PUSH_CMD='touch %s' % self.marker)
        self.assertNotEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertFalse(os.path.exists(self.marker), 'the push ran on a failing suite')
        self.assertIn('suite failed', r.stderr)

    def test_a_grep_of_a_failure_line_is_not_a_pass(self):
        """The exact shape of the mistake: the suite prints FAILED and exits 0 only if the exit code is ignored."""
        r = run(SUITE_CMD='echo "Ran 3 tests"; echo "FAILED (failures=1)"; exit 1',
                GATE_CMD='true', PUSH_CMD='touch %s' % self.marker)
        self.assertNotEqual(r.returncode, 0)
        self.assertFalse(os.path.exists(self.marker))

    def test_a_failing_gate_stops_the_push(self):
        r = run(SUITE_CMD='true', GATE_CMD='exit 7', PUSH_CMD='touch %s' % self.marker)
        self.assertNotEqual(r.returncode, 0)
        self.assertFalse(os.path.exists(self.marker))
        self.assertIn('gate failed', r.stderr)

    def test_a_green_suite_and_gate_push(self):
        r = run(SUITE_CMD='true', GATE_CMD='true', PUSH_CMD='touch %s' % self.marker)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(os.path.exists(self.marker))

    def test_no_push_command_pushes_nothing(self):
        r = run(SUITE_CMD='true', GATE_CMD='true', PUSH_CMD='')
        self.assertEqual(r.returncode, 0)
        self.assertIn('nothing was pushed', r.stderr)


if __name__ == '__main__':
    unittest.main()
