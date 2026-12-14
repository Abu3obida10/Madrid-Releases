"""The mirror's rule is a function, and the function's numbers are the ones the workflow used to spell by hand.

Owner 2026-12-08 (parent): the rule lived as two `if` lines in live-lane-mirror.yml, which is how the hole opened
- a rule in a YAML file nobody watches. It is scripts/mirror_exit.py now: 0 and 2 pass, every other code fails the
run with that same code. These tests hold the numbers, and two of them run live_from_lane.py for real so a change
to the codes underneath is caught at the source, not only in the wrapper.
"""
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import live_from_lane as L  # noqa: E402
import mirror_exit as M  # noqa: E402


def _run(rc=None):
    out = io.StringIO()
    stdout, sys.stdout = sys.stdout, out
    try:
        code = M.main(['mirror_exit.py'] + ([] if rc is None else [str(rc)]))
    finally:
        sys.stdout = stdout
    return code, out.getvalue()


class TheNumbersAreTheOnesTheWorkflowUsed(unittest.TestCase):
    """before: rc 0 -> 0, 1 -> 1, 2 -> 0, 3 -> 3. after: the same, from a function."""

    def test_the_four_codes_are_unchanged(self):
        self.assertEqual(_run(0)[0], 0)
        self.assertEqual(_run(1)[0], 1)
        self.assertEqual(_run(2)[0], 0)
        self.assertEqual(_run(3)[0], 3)

    def test_a_crash_keeps_its_own_number(self):
        self.assertEqual(_run(137)[0], 137)

    def test_only_zero_and_paused_pass(self):
        self.assertEqual([rc for rc in range(0, 12) if M.passes(rc)], [0, L.RC_PAUSED])

    def test_the_two_that_pass_say_what_they_saw(self):
        self.assertIn('read the lane', _run(0)[1])
        self.assertIn('paused or empty', _run(2)[1])

    def test_an_unreadable_lane_says_unreadable_and_not_just_a_number(self):
        code, text = _run(3)
        self.assertEqual(code, L.RC_UNREADABLE)
        self.assertIn('lane unreadable', text)
        self.assertIn('could not read live_ticks.json', text)

    def test_a_missing_or_junk_code_fails_rather_than_passing(self):
        for arg in (None, 'x'):
            code, text = _run(arg)
            self.assertEqual(code, 1, arg)
            self.assertIn('exited', text)


class TheCodesUnderneathAreStillWhatTheWrapperAssumes(unittest.TestCase):
    """Run live_from_lane.py for real: a wrapper that agrees with a stale constant is not agreement."""

    def _run_lane(self, lane_bytes=None, missing=False):
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        self.addCleanup(lambda: __import__('shutil').rmtree(root, ignore_errors=True))
        path = os.path.join(root, 'lane.json')
        if not missing:
            with open(path, 'w', encoding='utf-8') as fh:
                fh.write(lane_bytes)
        else:
            path = os.path.join(root, 'no-such-lane.json')
        p = subprocess.run([sys.executable, os.path.join(ROOT, 'scripts', 'live_from_lane.py'),
                            '--input', path, '--root', root],
                           capture_output=True, text=True, timeout=120)
        return p.returncode, p.stdout + p.stderr

    def test_an_unreadable_lane_really_returns_three(self):
        rc, text = self._run_lane(missing=True)
        self.assertEqual(rc, L.RC_UNREADABLE)
        self.assertIn('lane unreadable', text)

    def test_a_paused_lane_really_returns_two(self):
        rc, text = self._run_lane(json.dumps({'paused': True, 'matches': {}}))
        self.assertEqual(rc, L.RC_PAUSED)
        self.assertIn('paused', text)


class TheWorkflowCallsTheFunctionInsteadOfSpellingTheRule(unittest.TestCase):
    def setUp(self):
        self.text = open(os.path.join(ROOT, '.github', 'workflows', 'live-lane-mirror.yml'), encoding='utf-8').read()

    def test_the_workflow_calls_it_with_the_mirror_code(self):
        self.assertIn('python3 scripts/mirror_exit.py "$rc"', self.text)

    def test_the_rule_is_no_longer_spelled_in_the_yaml(self):
        self.assertNotIn('if [ "$rc" -eq 3 ]', self.text)
        self.assertNotIn('if [ "$rc" -ne 0 ] && [ "$rc" -ne 2 ]', self.text)


if __name__ == '__main__':
    unittest.main()
