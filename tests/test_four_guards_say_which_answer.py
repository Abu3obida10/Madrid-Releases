"""Four more guards, each on the three answers it owes: 0 it measured, 1 it found the thing, 3 it could not look.

  guard_channel_state_describes_the_channel   returned 2 for "nothing measured" - the only code in the repo that
                                              used 2. Three sites, all "could not read the input", all 3 now.
  guard_err_trap_does_not_exit                with no workflow files it scanned nothing and printed "no site": a
                                              green for a question it never asked. Empty tree -> 3.
  served_readers_guard                        "cannot read the evidence table" and "cannot read the manifest" are
                                              both 3. Its own comment already says why: a guard that answers fine
                                              to a question it could not ask is the shape this repo has been bitten by.
  verify_worker_build                         "the worker could not be read, so nothing about the deploy is known"
                                              was exit 1 - a verdict about a deploy it never saw. 3 now.

  (a) the state it exists for   a new snapshot / a stale row / an unknown state -> 1 (unchanged, and the verdicts
                                that were already 1 stay 1)
  (b) the state it must allow   a clean tree -> 0
  (c) its own failure           the input it must read is not there -> 3, never 1 and never 0
"""
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def run(name, *args):
    r = subprocess.run([sys.executable, os.path.join(ROOT, 'scripts', name)] + list(args),
                       capture_output=True, text=True, cwd=ROOT)
    return r.returncode, (r.stdout or '') + (r.stderr or '')


class TheFourAnswers(unittest.TestCase):

    # (c) guard_channel_state_describes_the_channel: the file it walks is not there
    def test_channel_state_with_no_file_is_not_measured(self):
        rc, out = run('guard_channel_state_describes_the_channel.py', '--dir', tempfile.mkdtemp())
        self.assertEqual(3, rc, 'a missing channels file answered %d, not 3:\n%s' % (rc, out))
        self.assertIn('nothing measured', out)

    # (c) guard_err_trap_does_not_exit: nothing to scan is not a pass
    def test_err_trap_with_no_workflows_is_not_measured(self):
        rc, out = run('guard_err_trap_does_not_exit.py', tempfile.mkdtemp())
        self.assertEqual(3, rc, 'an empty tree answered %d, not 3:\n%s' % (rc, out))
        self.assertIn('NOT MEASURED', out)

    # (b) guard_err_trap_does_not_exit: a tree it can read, with nothing to report, is green
    def test_err_trap_on_a_clean_workflow_is_zero(self):
        tree = tempfile.mkdtemp()
        os.makedirs(os.path.join(tree, '.github', 'workflows'))
        with open(os.path.join(tree, '.github', 'workflows', 'ok.yml'), 'w') as fh:
            fh.write('jobs:\n  a:\n    steps:\n      - run: |\n          echo hi\n')
        rc, out = run('guard_err_trap_does_not_exit.py', tree)
        self.assertEqual(0, rc, out)

    # (a) guard_err_trap_does_not_exit: the shape it exists for is still a 1
    def test_err_trap_on_the_offending_shape_is_one(self):
        tree = tempfile.mkdtemp()
        os.makedirs(os.path.join(tree, '.github', 'workflows'))
        with open(os.path.join(tree, '.github', 'workflows', 'bad.yml'), 'w') as fh:
            fh.write("jobs:\n  a:\n    steps:\n      - run: |\n"
                     "          set -euo pipefail\n"
                     "          trap 'rc=$?; exit $rc' ERR\n"
                     "          set +e\n"
                     "          gh api /x\n"
                     "          rc=$?\n")
        rc, out = run('guard_err_trap_does_not_exit.py', tree)
        self.assertEqual(1, rc, 'the shape the guard exists for must stay a refusal:\n' + out)

    # (c) served_readers_guard: no evidence table
    def test_served_readers_with_no_evidence_is_not_measured(self):
        rc, out = run('served_readers_guard.py', '--repo-dir', tempfile.mkdtemp())
        self.assertEqual(3, rc, 'a missing evidence table answered %d, not 3:\n%s' % (rc, out))
        self.assertIn('cannot read', out)

    # (c) verify_worker_build: the worker cannot be read at all
    def test_verify_worker_with_an_unreachable_worker_is_not_measured(self):
        rc, out = run('verify_worker_build.py', '--url', 'http://127.0.0.1:9/')
        self.assertEqual(3, rc, 'an unreachable worker answered %d, not 3:\n%s' % (rc, out))
        self.assertIn('NOT MEASURED', out)


if __name__ == '__main__':
    unittest.main()
