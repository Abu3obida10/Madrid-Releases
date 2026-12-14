"""A push is refused when the suite or the gate wrote anything into the tree.

Owner 2026-12-10 (parent). The suite runs inside the repository and every lane commits with `git add -A`, so a test
that writes a file publishes its output. That is not hypothetical: `match_details/m1.json` reached the served tree
as a 27-byte fixture marker, and commit 88727faa3 replaced four tracked data files with fixture content. Chasing
the tests one at a time misses the ones nobody has written yet; this refuses the push instead, and names the files.

Measured before the guard landed: the whole suite, 6657 tests in four chunks, left `git status --porcelain
--untracked-files=all` empty every time. So the guard breaks nothing today, and the first test that starts writing
will be caught by it rather than by a reader noticing a stray file in production.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PUSH = os.path.join(ROOT, 'scripts', 'push.sh')


def _repo(d):
    env = dict(os.environ, GIT_AUTHOR_NAME='t', GIT_AUTHOR_EMAIL='t@t', GIT_COMMITTER_NAME='t',
               GIT_COMMITTER_EMAIL='t@t')
    subprocess.run(['git', 'init', '-q', d], check=True)
    with open(os.path.join(d, 'kept.txt'), 'w') as f:
        f.write('a row\n')
    subprocess.run(['git', '-C', d, 'add', '-A'], check=True)
    subprocess.run(['git', '-C', d, 'commit', '-qm', 'base'], check=True, env=env)
    return env


class ThePushRefusesATreeTheChecksChanged(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)
        self.receipts = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.receipts, ignore_errors=True)
        self.env = _repo(self.d)

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)
        shutil.rmtree(self.receipts, ignore_errors=True)

    def _run(self, suite, push_cmd='touch pushed.txt'):
        env = dict(self.env, SUITE_CMD=suite, GATE_CMD='true', PUSH_CMD=push_cmd,
                   PUSH_RECEIPT_DIR=self.receipts)
        return subprocess.run(['bash', PUSH], cwd=self.d, env=env, capture_output=True, text=True)

    def test_a_file_the_suite_creates_refuses_the_push_and_is_named(self):
        r = self._run('touch stray.json')
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn('refusing to push', r.stderr)
        self.assertIn('stray.json', r.stderr, 'the refusal has to name the file it refused on')
        self.assertFalse(os.path.exists(os.path.join(self.d, 'pushed.txt')),
                         'the push command ran on a tree the suite had changed')

    def test_a_tracked_file_the_suite_rewrites_refuses_the_push(self):
        r = self._run('echo changed > kept.txt')
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn('kept.txt', r.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.d, 'pushed.txt')))

    def test_a_suite_that_writes_nothing_still_pushes(self):
        r = self._run('true')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(os.path.exists(os.path.join(self.d, 'pushed.txt')),
                        'a clean run has to reach the push, or the guard is just a wall')

    def test_a_file_that_was_already_there_is_not_this_runs_doing(self):
        """The comparison is against a snapshot, not against an empty status.

        An untracked file that was sitting there before the checks is not something the checks wrote, and refusing
        on it is the guard nobody can pass. The old behaviour (test_push_script: an untracked file does not block
        the push) is kept for that case, and only a file the checks create or rewrite refuses.
        """
        with open(os.path.join(self.d, 'already-here.json'), 'w') as f:
            f.write('{}\n')
        r = self._run('true')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(os.path.exists(os.path.join(self.d, 'pushed.txt')))

    def test_a_second_run_with_a_receipt_still_pushes_a_clean_tree(self):
        """The receipt path skips the suite, not the tree: a clean tree with a receipt pushes as before."""
        self.assertEqual(self._run('true').returncode, 0)
        os.remove(os.path.join(self.d, 'pushed.txt'))
        r = self._run('true')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(os.path.exists(os.path.join(self.d, 'pushed.txt')))

    def test_the_guard_is_in_the_script_the_lanes_call(self):
        with open(PUSH, encoding='utf-8') as fh:
            src = fh.read()
        self.assertIn('refuse_if_the_checks_wrote_anything', src)
        self.assertLess(src.index('refuse_if_the_checks_wrote_anything\n\nif [ -z "$PUSH_CMD" ]'),
                        src.index('bash -c "$PUSH_CMD"'),
                        'the guard has to sit before the push, not after it')


if __name__ == '__main__':
    unittest.main()
