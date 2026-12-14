"""A push that touches a shared module runs the whole suite - and can pass.

Owner 2026-12-11 (parent): the whole-suite command was raw `unittest discover`, which does not read
scripts/known_failures.txt. That made the shared-module rule impossible to satisfy while any baseline entry
was open: the guard failed on every recorded failure, so it never judged the push at all. It is the same
family as a step that cannot fail.

It is still the whole suite, judged the way every lane judges it: a new failure blocks, a known one does not.
Both halves are tested here, because a change that only proved the first half would be a rubber stamp.
"""
import os
import subprocess
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, 'scripts', 'push.sh')
RUNNER = os.path.join(ROOT, 'scripts', 'run_tests.py')
SELECTOR = os.path.join(ROOT, 'scripts', 'tests_for_paths.py')

FAILING = '''import unittest


class A(unittest.TestCase):
    def test_one(self):
        self.fail("the failure this fixture carries")
'''


class ASharedModulePushIsJudgedByTheBaseline(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.repo = os.path.join(self.dir, 'repo')
        os.makedirs(os.path.join(self.repo, 'scripts'))
        os.makedirs(os.path.join(self.repo, 'tests'))
        self.marker = os.path.join(self.dir, 'pushed')
        self.git('init', '-q')
        self.git('-c', 'user.email=t@t', '-c', 'user.name=t', 'commit', '-q', '--allow-empty', '-m', 'root')

    def git(self, *args):
        return subprocess.run(['git'] + list(args), cwd=self.repo, capture_output=True, text=True)

    def tree(self, baseline_line):
        """A tree that touches a shared module and carries one failing test."""
        import shutil
        shutil.copy(RUNNER, os.path.join(self.repo, 'scripts', 'run_tests.py'))
        # 2026-12-13 (parent 04:26): push.sh narrows a shared-module push to the tests that reach the changed path,
        # through scripts/tests_for_paths.py. The fixture claimed to be "a tree that touches a shared module" but
        # carried only the runner, so the selector was missing, push.sh died on it with no message, and both halves of
        # this test failed on a tree that could never have pushed anything. The fixture now carries what the real tree
        # has; push.sh also says so out loud and falls back to the whole suite instead of exiting silently.
        shutil.copy(SELECTOR, os.path.join(self.repo, 'scripts', 'tests_for_paths.py'))
        with open(os.path.join(self.repo, 'scripts', 'known_failures.txt'), 'w', encoding='utf-8') as fh:
            fh.write(baseline_line)
        with open(os.path.join(self.repo, 'scripts', 'feed_stamp.py'), 'w', encoding='utf-8') as fh:
            fh.write('# the shared module this push touches\n')
        with open(os.path.join(self.repo, 'tests', 'test_a_fixture_failure.py'), 'w', encoding='utf-8') as fh:
            fh.write(FAILING)
        # The real tree ignores bytecode; without this the runner's own __pycache__ counts as the checks
        # writing into the tree, and the push is refused for a reason that has nothing to do with the suite.
        with open(os.path.join(self.repo, '.gitignore'), 'w', encoding='utf-8') as fh:
            fh.write('__pycache__/\n')
        self.git('add', '-A')
        self.git('-c', 'user.email=t@t', '-c', 'user.name=t', 'commit', '-q', '-m', 'fixture')

    def run_script(self, **env):
        e = dict(os.environ)
        e['PUSH_RECEIPT_DIR'] = os.path.join(self.dir, 'receipts')
        e['DIFF_CMD'] = 'echo scripts/feed_stamp.py'
        e['SUITE_CMD'] = 'true'          # the lane's own suite would pass; the shared module is what changes it
        e['GATE_CMD'] = 'true'
        # the workflow lint is its own test in the real tree (tests/test_every_run_block_is_valid_bash.py) and the
        # fixture tree carries no .github/workflows for it to read, so it is stood in for here. What this test decides
        # is whether the suite is judged against the baseline, not whether the workflows are valid bash.
        e['LINT_CMD'] = 'true'
        e['PUSH_CMD'] = 'touch %s' % self.marker
        e.update(env)
        return subprocess.run(['bash', SCRIPT], cwd=self.repo, env=e, capture_output=True, text=True)

    def test_the_whole_suite_it_runs_is_the_one_that_reads_the_baseline(self):
        text = open(SCRIPT, encoding='utf-8').read()
        self.assertIn('FULL_SUITE_CMD=${FULL_SUITE_CMD:-python3 scripts/run_tests.py}', text)

    def test_a_known_failure_does_not_block_a_shared_module_push(self):
        self.tree('tests.test_a_fixture_failure.A.test_one  # the fixture failure, recorded\n')
        r = self.run_script()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(os.path.exists(self.marker), 'the push did not run on a baseline-known failure')
        self.assertIn('full suite', r.stderr)

    def test_a_new_failure_still_blocks_a_shared_module_push(self):
        self.tree('')  # nothing on the baseline, so this failure is new
        r = self.run_script()
        self.assertNotEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertFalse(os.path.exists(self.marker), 'the push ran on a new failure')
        self.assertIn('suite failed', r.stderr)


if __name__ == '__main__':
    unittest.main()
