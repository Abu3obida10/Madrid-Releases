"""A refused push re-sends the built file; it never replays this lane's commit with a rebase.

2026-12-15 (parent 18:51 Cairo). match_channels.json had not moved since 12:39:33Z while its lane ran every few
minutes, because the build succeeded and the push failed every time: run 285 logged "could not push after 8
attempts", with attempts 6, 7 and 8 all refused.

The loop was retrying with `git rebase -q origin/main`. A rebase replays this lane's commit on top of a main that
four other lanes move every few seconds; the moment one of them touched a file this lane also staged, the rebase
conflicts and the step exits - the same failure the workflow's own comments record from runs 157 and 338. The wait
between attempts was 1-4 seconds, which lines the next attempt up with the same collision.

What the loop does now: the files the build produced are copied out before the first attempt, a refused push is
followed by `git fetch` + `git reset --hard origin/main`, the copies are put back and re-committed, the wait grows
with the attempt, and the cap is 12 rather than 8.

2026-12-17 (parent 20:28 EET): the carry itself moved to scripts/carry_the_build.py, and this file used to assert the
shell shape it had before that - `KEEP=/tmp/keep-built` and a `cp` back - which is a line of code, not the behaviour
the lane needs. It failed on main for that reason alone, while the lane was carrying the build correctly. The owner's
call: the test measures the behaviour. So the carry is now exercised for real in a throwaway repository - a build is
snapshotted, another lane wins the race, the tree is reset, and the pushed file is the built one - and the step is
held to calling the tool's three subcommands in the order that makes that true, not to how the copy is spelled.
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKFLOW = os.path.join(HERE, '.github', 'workflows', 'match-channels-file.yml')
CARRY = os.path.join(HERE, 'scripts', 'carry_the_build.py')


def push_step():
    text = open(WORKFLOW, encoding='utf-8').read()
    start = text.index('      - name: State, commit, push')
    end = text.index('      - name:', start + 10)
    return text[start:end]


def git(cwd, *args):
    return subprocess.run(['git'] + list(args), cwd=cwd, capture_output=True, text=True)


def carry(cwd, *args):
    return subprocess.run([sys.executable, CARRY] + list(args), cwd=cwd, capture_output=True, text=True)


def make_repo(tmp, body='{"updated":"old"}'):
    """A clone whose origin/main already carries one published file, so a later push can lose a race."""
    origin = os.path.join(tmp, 'origin.git')
    git(tmp, 'init', '--bare', '-q', '-b', 'main', origin)
    work = os.path.join(tmp, 'work')
    git(tmp, 'clone', '-q', origin, work)
    git(work, 'config', 'user.name', 'lane-bot')
    git(work, 'config', 'user.email', 'lane-bot@example.invalid')
    with open(os.path.join(work, 'match_channels.json'), 'w', encoding='utf-8') as f:
        f.write(body)
    git(work, 'add', '--', 'match_channels.json')
    git(work, 'commit', '-qm', 'the published file')
    git(work, 'push', '-q', 'origin', 'HEAD:main')
    return work


def another_lane_pushes(work, name='match_center.json'):
    """A second clone publishes a different file, so the first clone's push is a lost race and not a permission."""
    other = work + '-other'
    origin = git(work, 'remote', 'get-url', 'origin').stdout.strip()
    git(os.path.dirname(work), 'clone', '-q', origin, other)
    git(other, 'config', 'user.name', 'other-lane')
    git(other, 'config', 'user.email', 'other-lane@example.invalid')
    with open(os.path.join(other, name), 'w', encoding='utf-8') as f:
        f.write('{"rows":1}')
    git(other, 'add', '--', name)
    git(other, 'commit', '-qm', 'another lane')
    git(other, 'push', '-q', 'origin', 'HEAD:main')


class ThePushLoopResendsTheBuiltFile(unittest.TestCase):
    def setUp(self):
        self.step = push_step()

    def test_a_refused_push_resets_to_main_instead_of_rebasing(self):
        self.assertIn('git reset -q --hard origin/main', self.step,
                      'a refused push resets onto the newest main')
        self.assertNotIn('git rebase', self.step,
                         'and never replays the commit with a rebase, which conflicts on a moving main')

    def test_the_lane_carries_the_build_with_the_tool_that_does_it(self):
        """The carry is the tool's, called in the only order that keeps the build: out, reset, back, then check."""
        snapshot = self.step.find('carry_the_build.py snapshot')
        loop = self.step.index('for i in $(seq 1 12)')
        reset = self.step.index('git reset -q --hard origin/main')
        restore = self.step.find('carry_the_build.py restore')
        verify = self.step.find('carry_the_build.py verify')
        self.assertNotEqual(snapshot, -1, 'the step does not snapshot the build before the first attempt')
        self.assertNotEqual(restore, -1, 'the step does not put the build back after the reset')
        self.assertNotEqual(verify, -1, 'the step does not check that the tree carries the build')
        self.assertLess(snapshot, loop, 'the snapshot has to be taken before the first attempt')
        self.assertLess(loop, reset, 'the reset happens inside the retry loop')
        self.assertLess(reset, restore, 'the build comes back after the reset, never before it')
        self.assertLess(restore, verify, 'the check runs on what the restore put back')

    def test_the_wait_grows_with_the_attempt(self):
        self.assertIn('sleep $(( (RANDOM % 10) + i * 5 ))', self.step,
                      'the wait grows with the attempt and stays jittered')

    def test_the_cap_is_twelve_and_giving_up_is_loud(self):
        self.assertIn('for i in $(seq 1 12); do', self.step, 'twelve attempts')
        self.assertIn('could not push after 12 attempts', self.step, 'and the failure names the cap')
        self.assertRegex(self.step, r'exit 1\s*$', 'the step still fails rather than reporting a publish')

    def test_the_commit_message_is_the_lane_s_own(self):
        # once for the first commit, once for the re-send after a refused push: the same words both times, so the
        # history does not read as two different things having happened
        self.assertEqual(len(re.findall(r'channels: the served file, built in its own lane', self.step)), 2,
                         'the re-sent commit carries the same message as the first one')


class ABuildSurvivesALostPush(unittest.TestCase):
    """The behaviour, in a repository, in the order the step runs it."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.work = make_repo(self.tmp)
        self.out = os.path.join(self.tmp, 'build-out')

    def build(self, body='{"updated":"built","matches":[1,2]}'):
        with open(os.path.join(self.work, 'match_channels.json'), 'w', encoding='utf-8') as f:
            f.write(body)
        git(self.work, 'add', '--', 'match_channels.json')
        return body

    def origin_bytes(self, name='match_channels.json'):
        out = subprocess.run(['git', 'show', 'origin/main:%s' % name], cwd=self.work, capture_output=True)
        return out.stdout.decode('utf-8')

    def test_the_file_the_lane_built_is_the_file_main_ends_up_with(self):
        built = self.build()
        snap = carry(self.work, 'snapshot', '--out', self.out)
        self.assertEqual(snap.returncode, 0, snap.stdout + snap.stderr)
        # the race: another lane publishes while this one is between attempts
        another_lane_pushes(self.work)
        self.assertNotEqual(self.origin_bytes(), built, 'the fixture has to lose the race for this test to mean')
        git(self.work, 'fetch', '-q', 'origin', 'main')
        git(self.work, 'reset', '-q', '--hard', 'origin/main')
        self.assertNotEqual(self.origin_bytes(), built,
                            'the reset alone leaves main\'s old file in the tree - that is the file it used to push')
        rest = carry(self.work, 'restore', '--from', self.out)
        self.assertEqual(rest.returncode, 0, rest.stdout + rest.stderr)
        staged = git(self.work, 'diff', '--cached', '--name-only').stdout.split()
        self.assertIn('match_channels.json', staged, 'the restored build is staged by path, ready to commit')
        ver = carry(self.work, 'verify', '--from', self.out)
        self.assertEqual(ver.returncode, 0, 'the tree carries this run\'s build before the push: %s'
                         % (ver.stdout + ver.stderr))
        git(self.work, 'commit', '-qm', 'channels: the served file, built in its own lane')
        push = git(self.work, 'push', '-q', 'origin', 'HEAD:main')
        self.assertEqual(push.returncode, 0, push.stderr)
        self.assertEqual(self.origin_bytes(), built,
                         'the push sent the file this run built, not the one the reset put back')

if __name__ == '__main__':
    unittest.main()
