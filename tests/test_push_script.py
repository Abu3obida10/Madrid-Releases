"""The push guard: a failing suite must stop the push, the guard must have been seen to fail, and it must be
able to finish.

Owner 2026-12-07 (parent): a red suite reached main twice because the push decision came from a grep of the test
output rather than from the test process. 2026-12-10 (parent): the guard could not finish - the suite ran past the
caller's limit and the push was the last line - so it resumes now from a receipt keyed to the exact tree.

These tests run the real script against a real git tree in a temp directory: the clean-tree rule and the receipt
are part of what is being tested, so a fake tree would test nothing.
"""
import os
import shutil
import subprocess
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, 'scripts', 'push.sh')


class PushGuard(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.repo = os.path.join(self.dir, 'repo')
        os.makedirs(self.repo)
        self.marker = os.path.join(self.dir, 'pushed')
        self.counter = os.path.join(self.dir, 'suite_runs')
        self.git('init', '-q')
        self.git('-c', 'user.email=t@t', '-c', 'user.name=t', 'commit', '-q', '--allow-empty', '-m', 'root')

    def git(self, *args):
        return subprocess.run(['git'] + list(args), cwd=self.repo, capture_output=True, text=True)

    def run_script(self, **env):
        e = dict(os.environ)
        # The guard's own settings must come from this test, not from whatever called the test: a suite run
        # inside push.sh inherits that push's SUITE_CMD, and the "declares no suite" case would then never see
        # the default it is testing.
        for inherited in ('SUITE_CMD', 'FULL_SUITE_CMD', 'GATE_CMD', 'PUSH_CMD', 'DIFF_CMD', 'LINT_CMD'):
            e.pop(inherited, None)
        # The lint step is not what these tests are about, and the real one is a command this temp repo does not
        # have: it ran `python3 scripts/run_tests.py tests.test_every_run_block_is_valid_bash` inside a repo with no
        # scripts/ at all, failed with 'can't open file', and nine tests here went red on main without the gate ever
        # running its own tests. A stand-in that passes is the same shape as GATE_CMD above.
        e.setdefault('LINT_CMD', 'true')
        e['PUSH_RECEIPT_DIR'] = os.path.join(self.dir, 'receipts')
        e.update(env)
        return subprocess.run(['bash', SCRIPT], cwd=self.repo, env=e, capture_output=True, text=True)

    def suite_that(self, exit_code, count=True):
        """A suite stand-in that records that it ran, then exits with `exit_code`."""
        if count:
            return 'echo run >> %s; exit %d' % (self.counter, exit_code)
        return 'exit %d' % exit_code

    def runs(self):
        try:
            return len(open(self.counter).read().split())
        except OSError:
            return 0

    def test_a_failing_suite_stops_the_push(self):
        r = self.run_script(SUITE_CMD=self.suite_that(1), GATE_CMD='true', PUSH_CMD='touch %s' % self.marker)
        self.assertNotEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertFalse(os.path.exists(self.marker), 'the push ran on a failing suite')
        self.assertIn('suite failed', r.stderr)

    def test_a_grep_of_a_failure_line_is_not_a_pass(self):
        """The exact shape of the mistake: the suite prints FAILED and exits 0 only if the exit code is ignored."""
        r = self.run_script(SUITE_CMD='echo "Ran 3 tests"; echo "FAILED (failures=1)"; exit 1',
                            GATE_CMD='true', PUSH_CMD='touch %s' % self.marker)
        self.assertNotEqual(r.returncode, 0)
        self.assertFalse(os.path.exists(self.marker))

    def test_a_failing_gate_stops_the_push(self):
        r = self.run_script(SUITE_CMD='true', GATE_CMD='exit 7', PUSH_CMD='touch %s' % self.marker)
        self.assertNotEqual(r.returncode, 0)
        self.assertFalse(os.path.exists(self.marker))
        self.assertIn('gate failed', r.stderr)

    def test_a_green_suite_and_gate_push(self):
        r = self.run_script(SUITE_CMD='true', GATE_CMD='true', PUSH_CMD='touch %s' % self.marker)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(os.path.exists(self.marker))

    def test_no_push_command_pushes_nothing(self):
        r = self.run_script(SUITE_CMD='true', GATE_CMD='true', PUSH_CMD='')
        self.assertEqual(r.returncode, 0)
        self.assertIn('nothing was pushed', r.stderr)

    def test_a_second_call_on_the_same_tree_reads_the_receipt_instead_of_rerunning_the_suite(self):
        env = dict(SUITE_CMD=self.suite_that(0), GATE_CMD='true', PUSH_CMD='touch %s' % self.marker)
        first = self.run_script(**env)
        self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
        second = self.run_script(**env)
        self.assertEqual(second.returncode, 0, second.stdout + second.stderr)
        self.assertEqual(self.runs(), 1, 'the suite ran again on the same tree')
        self.assertIn('already passed on this tree', second.stdout)

    def test_a_new_commit_needs_the_suite_again(self):
        env = dict(SUITE_CMD=self.suite_that(0), GATE_CMD='true', PUSH_CMD='touch %s' % self.marker)
        self.run_script(**env)
        self.git('-c', 'user.email=t@t', '-c', 'user.name=t', 'commit', '-q', '--allow-empty', '-m', 'next')
        self.run_script(**env)
        self.assertEqual(self.runs(), 2, 'a receipt from another tree was reused')

    def test_an_untracked_file_does_not_block_the_push(self):
        """A build artifact that is not in the commit does not change what the sha names."""
        with open(os.path.join(self.repo, 'built.json'), 'w') as fh:
            fh.write('{}\n')
        r = self.run_script(SUITE_CMD='true', GATE_CMD='true', PUSH_CMD='touch %s' % self.marker)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(os.path.exists(self.marker))

    def test_an_uncommitted_change_is_refused(self):
        path = os.path.join(self.repo, 'x.txt')
        with open(path, 'w') as fh:
            fh.write('x\n')
        self.git('add', 'x.txt')
        self.git('-c', 'user.email=t@t', '-c', 'user.name=t', 'commit', '-q', '-m', 'x')
        with open(path, 'w') as fh:
            fh.write('changed after the commit\n')
        r = self.run_script(SUITE_CMD='true', GATE_CMD='true', PUSH_CMD='touch %s' % self.marker)
        self.assertNotEqual(r.returncode, 0)
        self.assertFalse(os.path.exists(self.marker))
        self.assertIn('uncommitted changes', r.stderr)


if __name__ == '__main__':
    unittest.main()


class TheNarrowDefault(unittest.TestCase):
    """Parent 2026-12-10 (15:23, 15:24): the default ran the whole suite and the gate on every lane push, both were
    red on main, and 46 lanes stopped pushing. The default now runs no suite and always runs the gate; a lane declares
    its own suite in its own workflow, and a push that touches a shared module runs the whole suite instead."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.repo = os.path.join(self.dir, 'repo')
        os.makedirs(self.repo)
        self.gate_runs = os.path.join(self.dir, 'gate_runs')
        self.lane_runs = os.path.join(self.dir, 'lane_runs')
        self.full_runs = os.path.join(self.dir, 'full_runs')
        # 5b64c7cb made a shared module run the tests that reach it (scripts/tests_for_paths.py) instead of the whole
        # suite, and the temp repo had no scripts/ at all, so that command failed and the four subtests below read an
        # empty verdict. Two stand-ins: one that selects a module, one that records being run.
        os.makedirs(os.path.join(self.repo, 'scripts'), exist_ok=True)
        with open(os.path.join(self.repo, 'scripts', 'tests_for_paths.py'), 'w', encoding='utf-8') as f:
            f.write('print("tests.test_placeholder")\n')
        with open(os.path.join(self.repo, 'scripts', 'run_tests.py'), 'w', encoding='utf-8') as f:
            f.write('open(%r, "a").write("full\\n")\n' % self.full_runs)
        subprocess.run(['git', 'init', '-q'], cwd=self.repo, check=True)
        # 2026-12-13: the two stand-ins above are code that runs, and push.sh refuses a tree where code that runs is
        # not in the commit - correctly. Written but uncommitted, they made six of these tests read the guard's own
        # refusal as a failure of the thing they test. They belong in the root commit like any other file in a repo.
        subprocess.run(['git', 'add', '--', 'scripts/tests_for_paths.py', 'scripts/run_tests.py'],
                       cwd=self.repo, check=True)
        subprocess.run(['git', '-c', 'user.email=t@t', '-c', 'user.name=t', 'commit', '-q', '-m', 'r'],
                       cwd=self.repo, check=True)

    def run_script(self, **env):
        e = dict(os.environ)
        # The guard's own settings must come from this test, not from whatever called the test: a suite run
        # inside push.sh inherits that push's SUITE_CMD, and the "declares no suite" case would then never see
        # the default it is testing.
        for inherited in ('SUITE_CMD', 'FULL_SUITE_CMD', 'GATE_CMD', 'PUSH_CMD', 'DIFF_CMD', 'LINT_CMD'):
            e.pop(inherited, None)
        # The lint step is not what these tests are about, and the real one is a command this temp repo does not
        # have: it ran `python3 scripts/run_tests.py tests.test_every_run_block_is_valid_bash` inside a repo with no
        # scripts/ at all, failed with 'can't open file', and nine tests here went red on main without the gate ever
        # running its own tests. A stand-in that passes is the same shape as GATE_CMD above.
        e.setdefault('LINT_CMD', 'true')
        e['PUSH_RECEIPT_DIR'] = os.path.join(self.dir, 'receipts')
        e['PUSH_CMD'] = ''
        e['GATE_CMD'] = 'echo gate >> %s' % self.gate_runs
        e['FULL_SUITE_CMD'] = 'echo full >> %s' % self.full_runs
        e.update(env)
        return subprocess.run(['bash', SCRIPT], cwd=self.repo, env=e, capture_output=True, text=True)

    def count(self, path):
        try:
            return len(open(path).read().split())
        except OSError:
            return 0

    def test_the_gate_runs_even_when_the_lane_declares_no_suite(self):
        r = self.run_script()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.count(self.gate_runs), 1, 'the gate is not optional')
        self.assertEqual(self.count(self.lane_runs), 0)
        self.assertIn('declares no suite', r.stderr)

    def test_the_real_gate_command_runs_when_the_repo_has_scripts(self):
        """The stand-in above proves the gate is not optional; this proves the real default executes. Parent 2026-12-13:
        "مش بس إن الشجرة الفاضية بتعدّي، كمان إن الحالة الحقيقية بتتنفّذ". The repo here carries scripts/ like the
        real tree, GATE_CMD is left unset so push.sh builds its own default, and that default has to reach the file."""
        gate = os.path.join(self.repo, 'scripts', 'team_country_gate.py')
        real_gate_runs = os.path.join(self.dir, 'real_gate_runs')
        with open(gate, 'w', encoding='utf-8') as f:
            f.write('open(%r, "a").write("real gate\\n")\n' % real_gate_runs)
        subprocess.run(['git', 'add', '--', 'scripts/team_country_gate.py'], cwd=self.repo, check=True)
        subprocess.run(['git', '-c', 'user.email=t@t', '-c', 'user.name=t', 'commit', '-q', '-m', 'gate'],
                       cwd=self.repo, check=True)
        r = self.run_script(GATE_CMD='')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("can't open file", r.stderr)
        # The stand-in writes to self.gate_runs and the real command writes to its own file, so this cannot pass on
        # the stand-in: the file that has content is the one only the real default can reach.
        self.assertGreaterEqual(self.count(real_gate_runs), 1, 'the default gate command did not run')
        self.assertEqual(self.count(self.gate_runs), 0, 'the stand-in ran, so GATE_CMD was not the real default')

    def test_a_failing_real_gate_stops_the_push(self):
        """The other half: the same real command exiting non-zero must refuse. A guard green on a repo where it never
        ran is the failure mode this pair exists to rule out."""
        gate = os.path.join(self.repo, 'scripts', 'team_country_gate.py')
        real_gate_runs = os.path.join(self.dir, 'real_gate_runs')
        with open(gate, 'w', encoding='utf-8') as f:
            f.write('import sys\nopen(%r, "a").write("real gate\\n")\nsys.exit(3)\n' % real_gate_runs)
        subprocess.run(['git', 'add', '--', 'scripts/team_country_gate.py'], cwd=self.repo, check=True)
        subprocess.run(['git', '-c', 'user.email=t@t', '-c', 'user.name=t', 'commit', '-q', '-m', 'gate-red'],
                       cwd=self.repo, check=True)
        r = self.run_script(GATE_CMD='', PUSH_RECEIPT_DIR=os.path.join(self.dir, 'receipts-red'))
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('the feed gate failed', r.stderr)
        self.assertGreaterEqual(self.count(real_gate_runs), 1)
        self.assertEqual(self.count(self.gate_runs), 0, 'the stand-in ran, so GATE_CMD was not the real default')

    def test_a_lane_suite_is_what_runs_when_nothing_shared_moved(self):
        r = self.run_script(SUITE_CMD='echo lane >> %s' % self.lane_runs,
                            DIFF_CMD='echo data/competition_country.json')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.count(self.lane_runs), 1)
        self.assertEqual(self.count(self.full_runs), 0)
        self.assertEqual(self.count(self.gate_runs), 1)

    def test_a_push_that_touches_a_shared_module_runs_the_full_suite(self):
        for shared in ('scripts/feed_stamp.py', 'scripts/match_identity.py', 'scripts/ar_text.py',
                       'scripts/net_url.py'):
            with self.subTest(shared=shared):
                for path in (self.lane_runs, self.full_runs, self.gate_runs):
                    if os.path.exists(path):
                        os.unlink(path)
                # a receipt is keyed to the sha, so each subtest needs its own or the second run reads the first's
                r = self.run_script(SUITE_CMD='echo lane >> %s' % self.lane_runs,
                                    DIFF_CMD='echo data/other.json; echo %s' % shared,
                                    PUSH_RECEIPT_DIR=os.path.join(self.dir, 'receipts-' + shared.replace('/', '-')))
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual(self.count(self.full_runs), 1, '%s did not force the full suite' % shared)
                self.assertEqual(self.count(self.lane_runs), 0)
                self.assertIn(shared, r.stderr)


class StateJsonConflictOnTheRebase(unittest.TestCase):
    """A rebase that stops only on `state.json` is finished on the copy this build wrote.

    2026-12-14 (parent 14:08 Cairo): refresh-match-details run 344 (11:43Z) built the deep dataset and then could not
    publish it - 'CONFLICT (content): Merge conflict in state.json' and 'refusing to push: rebasing this commit onto
    origin/main failed'. push.sh already had the resolution for that case, but only on the PUSH_NO_REBASE=1 branch,
    and this lane did not set it. These tests run the real script against a real bare remote: the flag must land the
    commit with THIS build's state.json, and without the flag the same tree must still refuse, so the flag is what
    makes the difference and not something else in the harness.
    """

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.origin = os.path.join(self.dir, 'origin.git')
        subprocess.run(['git', 'init', '-q', '--bare', self.origin], check=True, capture_output=True)
        self.repo = os.path.join(self.dir, 'repo')
        self.racer = os.path.join(self.dir, 'racer')
        for path in (self.repo, self.racer):
            subprocess.run(['git', 'clone', '-q', self.origin, path], check=True, capture_output=True)
            self.git(path, 'checkout', '-q', '-b', 'main')
        self.git(self.repo, 'config', 'user.email', 't@t')
        self.git(self.repo, 'config', 'user.name', 't')
        self.git(self.racer, 'config', 'user.email', 't@t')
        self.git(self.racer, 'config', 'user.name', 't')
        open(os.path.join(self.repo, 'state.json'), 'w').write('{"v": 0}\n')
        open(os.path.join(self.repo, 'built.json'), 'w').write('{"built": false}\n')
        self.git(self.repo, 'add', '-A')
        self.git(self.repo, 'commit', '-qm', 'base')
        self.git(self.repo, 'push', '-q', 'origin', 'HEAD:main')
        self.git(self.racer, 'pull', '-q', 'origin', 'main')

    def git(self, path, *args):
        return subprocess.run(['git'] + list(args), cwd=path, capture_output=True, text=True)

    def ours(self):
        open(os.path.join(self.repo, 'state.json'), 'w').write('{"v": "ours"}\n')
        open(os.path.join(self.repo, 'built.json'), 'w').write('{"built": true}\n')
        self.git(self.repo, 'add', '-A')
        self.git(self.repo, 'commit', '-qm', 'this build')

    def theirs(self):
        open(os.path.join(self.racer, 'state.json'), 'w').write('{"v": "theirs"}\n')
        self.git(self.racer, 'add', '-A')
        self.git(self.racer, 'commit', '-qm', 'another lane')
        self.git(self.racer, 'push', '-q', 'origin', 'HEAD:main')

    def run_script(self, **env):
        e = dict(os.environ)
        for inherited in ('SUITE_CMD', 'FULL_SUITE_CMD', 'GATE_CMD', 'PUSH_CMD', 'DIFF_CMD', 'LINT_CMD',
                          'PUSH_NO_REBASE'):
            e.pop(inherited, None)
        e['LINT_CMD'] = 'true'
        e['SUITE_CMD'] = 'true'
        e['GATE_CMD'] = 'true'
        e['PUSH_CMD'] = 'git push origin HEAD:main'
        e['PUSH_RECEIPT_DIR'] = os.path.join(self.dir, 'receipts')
        e.update(env)
        return subprocess.run(['bash', SCRIPT], cwd=self.repo, env=e, capture_output=True, text=True)

    def landed(self):
        return self.git(self.dir, '--git-dir', self.origin, 'show', 'main:state.json').stdout.strip()

    def test_the_conflict_is_resolved_on_the_copy_this_build_wrote(self):
        self.ours()
        self.theirs()
        r = self.run_script(PUSH_NO_REBASE='1')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.landed(), '{"v": "ours"}', 'the build that just ran wrote that file')
        self.assertIn('resolved a state.json-only conflict', r.stderr)

    def test_without_the_flag_the_same_tree_refuses(self):
        self.ours()
        self.theirs()
        r = self.run_script()
        self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
        self.assertIn('refusing to push', r.stderr)
        self.assertEqual(self.landed(), '{"v": "theirs"}', 'nothing landed from this build')

    def test_a_conflict_in_another_file_still_sends_the_caller_back(self):
        self.ours()
        self.theirs()
        open(os.path.join(self.racer, 'built.json'), 'w').write('{"built": "theirs"}\n')
        self.git(self.racer, 'add', '-A')
        self.git(self.racer, 'commit', '-qm', 'a real conflict')
        self.git(self.racer, 'push', '-q', 'origin', 'HEAD:main')
        r = self.run_script(PUSH_NO_REBASE='1')
        self.assertEqual(r.returncode, 4, r.stdout + r.stderr)
        self.assertIn('rebuild needed', r.stderr)

    def test_a_built_file_another_lane_rewrote_is_not_pushed_over(self):
        """Tonight's case, measured: #601 was cancelled at 21:33:47Z, its push landed at 21:37:14Z, and #603 was
        already building the same file. `cancel-in-progress` stops a job that has not started, not a step already
        working, and a lock would race the same way - both sides read it before either writes. The rebase here
        succeeds (nothing conflicts: the two commits touch the same file and git just replays ours on top), so
        without this check the push lands and the other lane's bytes are gone. The comparison is what stops it.
        """
        self.ours()
        open(os.path.join(self.racer, 'built.json'), 'w').write('{"built": "the other lane"}\n')
        self.git(self.racer, 'add', '-A')
        self.git(self.racer, 'commit', '-qm', 'another lane rewrote the artifact')
        self.git(self.racer, 'push', '-q', 'origin', 'HEAD:main')
        r = self.run_script(PUSH_NO_REBASE='1')
        self.assertEqual(r.returncode, 4, r.stdout + r.stderr)
        self.assertIn('rebuild needed', r.stderr)
        self.assertIn('built.json', r.stderr, 'the refusal has to name the file that moved')
        self.assertIn('the other lane', self.git(self.dir, '--git-dir', self.origin, 'show', 'main:built.json').stdout,
                      'the other lane\'s bytes are still what origin carries')


class TheTreeTheRebaseCouldNotCarry(unittest.TestCase):
    """A push rejection on a tree a guard dirtied is rescued, and a real conflict still refuses.

    Owner 2026-12-19 (parent 17:25 EET): live-lane-mirror failed seven runs in a row from 14:49Z to 15:19Z. The build
    was green - 74 tests, the content guard passed - and the retry died on `rebase: error: cannot rebase: You have
    unstaged changes`. The tree is clean when push.sh starts and the suite leaves it clean; the file that dirties it
    is `health/content_guard_allowed.json`, which is TRACKED in this repo and which `scripts/guard_content_not_lost.py`
    rewrites after the lane's commit, on purpose ("the lane stages its files, asserts nothing is left unstaged,
    commits, and only then calls this guard"). So the guard's own record is an unstaged change by the time the
    rejected push retries, and the rebase refused it. `match_live.json` stood at 14:46:26Z with twelve rows still
    saying `live`. These tests run the real script against a real bare remote, with a PUSH_CMD that writes that file
    exactly as the guard does before it pushes: the retry must carry the dirty tree and land, and a genuine conflict
    must still refuse and still leave the tree as this build had it.
    """

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.origin = os.path.join(self.dir, 'origin.git')
        subprocess.run(['git', 'init', '-q', '--bare', self.origin], check=True, capture_output=True)
        self.repo = os.path.join(self.dir, 'repo')
        self.racer = os.path.join(self.dir, 'racer')
        for path in (self.repo, self.racer):
            subprocess.run(['git', 'clone', '-q', self.origin, path], check=True, capture_output=True)
            self.git(path, 'checkout', '-q', '-b', 'main')
            self.git(path, 'config', 'user.email', 't@t')
            self.git(path, 'config', 'user.name', 't')
        os.makedirs(os.path.join(self.repo, 'health'))
        open(os.path.join(self.repo, 'built.json'), 'w').write('{"built": false}\n')
        open(os.path.join(self.repo, 'health', 'content_guard_allowed.json'), 'w').write('{"allowed": []}\n')
        self.git(self.repo, 'add', '-A')
        self.git(self.repo, 'commit', '-qm', 'base')
        self.git(self.repo, 'push', '-q', 'origin', 'HEAD:main')
        self.git(self.racer, 'pull', '-q', 'origin', 'main')
        self.allowed = os.path.join(self.repo, 'health', 'content_guard_allowed.json')

    def git(self, path, *args):
        return subprocess.run(['git'] + list(args), cwd=path, capture_output=True, text=True)

    def ours(self):
        open(os.path.join(self.repo, 'built.json'), 'w').write('{"built": true}\n')
        self.git(self.repo, 'add', '-A')
        self.git(self.repo, 'commit', '-qm', 'this build')

    def main_moves_on_another_file(self):
        """Another lane publishes a file this commit never touched, and its own copy of the guard's record.

        Measured on 2026-12-19: live-lane-mirror retried at 15:19:42Z with its own unstaged
        `health/content_guard_allowed.json`, and another lane committed its copy of that same tracked file at
        15:19:46Z - which is why the rebase answered `cannot rebase: You have unstaged changes`.
        """
        open(os.path.join(self.racer, 'centre.json'), 'w').write('{"rows": 1}\n')
        os.makedirs(os.path.join(self.racer, 'health'), exist_ok=True)
        open(os.path.join(self.racer, 'health', 'content_guard_allowed.json'), 'w').write(
            '{"allowed": ["another lane"]}\n')
        self.git(self.racer, 'add', '-A')
        self.git(self.racer, 'commit', '-qm', 'another lane')
        self.git(self.racer, 'push', '-q', 'origin', 'HEAD:main')

    def main_moves_on_the_same_file(self):
        open(os.path.join(self.racer, 'built.json'), 'w').write('{"built": "theirs"}\n')
        self.git(self.racer, 'add', '-A')
        self.git(self.racer, 'commit', '-qm', 'the same file')
        self.git(self.racer, 'push', '-q', 'origin', 'HEAD:main')

    def the_guard_writes_its_record_and_pushes(self):
        """The content guard's record is written after the commit and before the push, and another lane commits its
        own copy of that same tracked file while the push is in flight - the 15:19Z shape, where the rebase answered
        `cannot rebase: You have unstaged changes`."""
        wrapper = os.path.join(self.dir, 'pushcmd.sh')
        marker = os.path.join(self.dir, 'moved')
        open(wrapper, 'w').write(
            '#!/bin/bash\n'
            'printf \'{"allowed": ["one more row"]}\\n\' > health/content_guard_allowed.json\n'
            'if [ ! -e ' + marker + ' ]; then\n'
            '  touch ' + marker + '\n'
            '  git -C ' + self.racer + ' checkout -q -- . 2>/dev/null\n'
            '  printf \'{"allowed": ["another lane"]}\\n\' > ' + self.racer + '/health/content_guard_allowed.json\n'
            '  printf \'{"rows": 1}\\n\' > ' + self.racer + '/centre.json\n'
            '  git -C ' + self.racer + ' add -A && git -C ' + self.racer + ' commit -qm "another lane" '
            '&& git -C ' + self.racer + ' push -q origin HEAD:main\n'
            'fi\n'
            'exec git push origin HEAD:main\n')
        os.chmod(wrapper, 0o755)
        return wrapper

    def run_script(self, push_cmd):
        e = dict(os.environ)
        for inherited in ('SUITE_CMD', 'FULL_SUITE_CMD', 'GATE_CMD', 'PUSH_CMD', 'DIFF_CMD', 'LINT_CMD',
                          'PUSH_NO_REBASE', 'PUSH_ATTEMPTS'):
            e.pop(inherited, None)
        e['LINT_CMD'] = 'true'
        e['SUITE_CMD'] = 'true'
        e['GATE_CMD'] = 'true'
        e['PUSH_CMD'] = push_cmd
        e['PUSH_ATTEMPTS'] = '2'
        e['PUSH_RECEIPT_DIR'] = os.path.join(self.dir, 'receipts')
        return subprocess.run(['bash', SCRIPT], cwd=self.repo, env=e, capture_output=True, text=True)

    def landed(self, path):
        return self.git(self.dir, '--git-dir', self.origin, 'show', 'main:' + path).stdout.strip()

    def test_the_guard_record_no_longer_stops_the_retry(self):
        self.ours()
        r = self.run_script(self.the_guard_writes_its_record_and_pushes())
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.landed('built.json'), '{"built": true}', 'this build landed on the second attempt')
        self.assertEqual(self.landed('centre.json'), '{"rows": 1}', 'and so did the other lane')
        self.assertEqual(self.landed('health/content_guard_allowed.json'), '{"allowed": ["another lane"]}',
                         'the other lane\'s copy of the record is what main carries')
        self.assertEqual(self.git(self.repo, 'stash', 'list').stdout.strip(), '',
                         'nothing is left in the stash list: a stash there is a change nobody can see')

    def test_a_real_conflict_on_a_dirty_tree_still_refuses(self):
        self.ours()
        self.main_moves_on_the_same_file()
        r = self.run_script(self.the_guard_writes_its_record_and_pushes())
        # Owner 2026-12-19 (parent 21:24 EET): the contract changed on purpose, so the test moves with it, not the
        # guard. The tree still refuses and nothing of this build lands - but the reason is now the one that names
        # the file that moved (exit 4, rebuild), which is the same code the PUSH_NO_REBASE branch already uses for
        # "rebuild", so every lane that can rebuild handles it without learning a new number.
        self.assertEqual(r.returncode, 4, r.stdout + r.stderr)
        self.assertIn('rebuild needed', r.stderr)
        self.assertIn('built.json', r.stderr, 'the refusal names the file another lane moved')
        self.assertEqual(self.landed('built.json'), '{"built": "theirs"}', 'nothing of this build landed')
        self.assertEqual(self.git(self.repo, 'stash', 'list').stdout.strip(), '',
                         'a refusal must not leave a stash behind')
