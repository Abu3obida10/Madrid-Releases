"""guard_set_gate: a gate that could not read its own lane or its baseline has not judged anything.

It reported both as exit 1, which reads as "a guard is red" - a verdict about the guards it never ran.

  (a) the state it exists for   a guard that is red and not in the baseline -> 1 (unchanged)
  (b) the state it must allow   a recorded line that is green -> 0
  (c) its own failure           no guard lines in the lane, no baseline file -> 3

124 is deliberately NOT converted: `run()` returns it when the guard under test hits the timeout, and the gate
cannot tell that from a guard that returns 124 itself. It stays a recorded red, which is what it is today.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GUARD = os.path.join(ROOT, 'scripts', 'guard_set_gate.py')


def run(*args):
    r = subprocess.run([sys.executable, GUARD] + list(args), capture_output=True, text=True, cwd=ROOT)
    return r.returncode, (r.stdout or '') + (r.stderr or '')


def lane(lines):
    path = os.path.join(tempfile.mkdtemp(), 'guards.yml')
    body = 'jobs:\n  guards:\n    env:\n      GUARDS: |\n' + ''.join('        %s\n' % l for l in lines)
    open(path, 'w').write(body)
    return path


class TheGateItself(unittest.TestCase):

    # (c) it could not read the lane
    def test_guard_set_gate_cannot_read_a_lane_with_no_guard_lines(self):
        path = os.path.join(tempfile.mkdtemp(), 'guards.yml')
        open(path, 'w').write('jobs: {}\n')
        rc, out = run('--lane', path, '--baseline', os.path.join(tempfile.mkdtemp(), 'b.json'))
        self.assertEqual(3, rc, 'an empty lane answered %d, not 3:\n%s' % (rc, out))
        self.assertIn('NOT MEASURED', out)

    # (c) it could not read the baseline
    def test_guard_set_gate_cannot_read_a_missing_baseline(self):
        rc, out = run('--lane', lane(["-c 'print(1)'"]),
                      '--baseline', '/nonexistent/guards_baseline.json')
        self.assertEqual(3, rc, 'a missing baseline answered %d, not 3:\n%s' % (rc, out))
        self.assertIn('NOT MEASURED', out)

    # (b) a recorded line that runs green is a pass
    def test_guard_set_gate_with_a_green_recorded_line_is_zero(self):
        path = lane(["-c 'print(1)'"])
        base = os.path.join(tempfile.mkdtemp(), 'b.json')
        with open(base, 'w') as fh:
            json.dump({"-c 'print(1)'": {'rc': 0, 'verdict_message': '', 'measured': True}}, fh)
        rc, out = run('--lane', path, '--baseline', base)
        self.assertEqual(0, rc, out)

    # (a) the state it exists for: a red line nobody recorded is still a 1
    def test_guard_set_gate_fails_an_unrecorded_red_line(self):
        path = lane(["-c 'raise SystemExit(1)'"])
        base = os.path.join(tempfile.mkdtemp(), 'b.json')
        with open(base, 'w') as fh:
            json.dump({"something/else.py": {'rc': 0, 'verdict_message': '', 'measured': True}}, fh)
        rc, out = run('--lane', path, '--baseline', base)
        self.assertEqual(1, rc, 'an unrecorded red must stay a refusal:\n' + out)

    # (b') a recorded red that goes green: good news with a chore, never a failed run
    def test_a_recorded_line_that_goes_green_warns_and_does_not_fail(self):
        path = lane(["-c 'print(1)'"])          # this line passes now
        base = os.path.join(tempfile.mkdtemp(), 'b.json')
        with open(base, 'w') as fh:
            json.dump({"-c 'print(1)'": {'rc': 1, 'verdict_message': 'was red', 'measured': True}}, fh)
        rc, out = run('--lane', path, '--baseline', base)
        self.assertEqual(0, rc, 'a tree that got better must not be red:\n' + out)
        self.assertIn('LOWER', out)
        self.assertIn('::warning::', out)


if __name__ == '__main__':
    unittest.main()
