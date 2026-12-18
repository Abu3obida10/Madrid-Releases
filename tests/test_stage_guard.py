"""The stage guard must be able to fail, and must not take the pipeline down when it is the thing that broke.

The rule it enforces: a lane may publish only files whose content it changed during its own run, and its commit must
sit on current origin/main. Both halves are tested here, plus the two failure kinds the guard must keep apart: a
finding stops the lane (exit 1), the guard's own error does not (exit 0, loudly).
"""
import json
import os
import shutil
import subprocess
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GUARD = os.path.join(ROOT, 'scripts', 'stage_guard.py')


def run(cwd, *args, **kw):
    return subprocess.run(args, cwd=cwd, capture_output=True, text=True, **kw)


class StageGuardTest(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)
        self.git('init', '-q', '-b', 'main')
        self.git('config', 'user.name', 't')
        self.git('config', 'user.email', 't@example.com')
        for name in ('a.json', 'b.json'):
            self.write(name, {'v': 1})
        self.git('add', '-A')
        self.git('commit', '-qm', 'base')
        self.git('update-ref', 'refs/remotes/origin/main', 'HEAD')
        self.snap = os.path.join(tempfile.gettempdir(), 'stage_guard_snapshot.json')

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def git(self, *args):
        return run(self.d, 'git', *args)

    def write(self, name, payload):
        with open(os.path.join(self.d, name), 'w') as fh:
            json.dump(payload, fh)

    def guard(self, *args):
        return run(self.d, 'python3', GUARD, *args)

    def test_own_output_is_allowed(self):
        self.assertEqual(self.guard('--snapshot', '--no-hook').returncode, 0)
        self.write('a.json', {'v': 2})
        self.git('add', '-A')
        r = self.guard('--check')
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn('every one changed by this run', r.stdout)
        self.git('commit', '-qm', 'a')
        r = self.guard('--check-commit', 'HEAD')
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_unchanged_file_that_differs_from_main_is_refused(self):
        """The stale-checkout publish: the file was already different when the run started, and the run stages it."""
        self.assertEqual(self.guard('--snapshot', '--no-hook').returncode, 0)
        self.write('b.json', {'v': 9})
        with open(self.snap) as fh:
            record = json.load(fh)
        import hashlib
        with open(os.path.join(self.d, 'b.json'), 'rb') as fh:
            record['b.json'] = hashlib.sha256(fh.read()).hexdigest()
        with open(self.snap, 'w') as fh:
            json.dump(record, fh)          # as if b.json already held this content at checkout
        self.git('add', '-A')
        r = self.guard('--check')
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn('REFUSING', r.stdout)
        self.assertIn('b.json', r.stdout)

    def test_commit_on_a_stale_base_is_refused(self):
        self.assertEqual(self.guard('--snapshot', '--no-hook').returncode, 0)
        self.write('a.json', {'v': 2})
        self.git('add', '-A')
        self.git('commit', '-qm', 'a')
        # another lane lands on main after this run checked out
        self.git('checkout', '-q', '-b', 'other', 'origin/main')
        self.write('b.json', {'v': 5})
        self.git('add', '-A')
        self.git('commit', '-qm', 'other')
        self.git('update-ref', 'refs/remotes/origin/main', 'HEAD')
        self.git('checkout', '-q', 'main')
        r = self.guard('--check-commit', 'HEAD')
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn('not built on current origin/main', r.stdout)

    def test_a_guard_error_is_not_measured_not_a_pass(self):
        # Owner 2026-12-18 (parent 08:38 Cairo): «أي حارس بيرجع 0 لما ميقدرش يقيس ... يتصلح لـ3 مع ::error::.»
        # This asserted exit 0 with "INTERNAL ERROR" in the log - a crash read as a pass. It is still not a finding:
        # it exits 3, NOT MEASURED, and says both things on the line.
        if os.path.exists(self.snap):
            os.unlink(self.snap)
        r = self.guard('--check')
        self.assertEqual(r.returncode, 3, r.stdout)
        self.assertIn('::error::', r.stdout)
        self.assertIn('INTERNAL ERROR', r.stdout)
        self.assertIn('not a finding and not a pass', r.stdout)

    def test_hook_is_installed_and_runs_the_index_check(self):
        self.assertEqual(self.guard('--snapshot').returncode, 0)
        hook = os.path.join(self.d, '.git', 'hooks', 'pre-commit')
        self.assertTrue(os.path.exists(hook))
        self.assertTrue(os.access(hook, os.X_OK))
        self.write('a.json', {'v': 3})
        self.git('add', '-A')
        r = self.git('commit', '-m', 'a')          # the hook runs on its own here
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == '__main__':
    unittest.main()
