"""A build survives a lost push, and the push sends the build and not the tip.

Owner 2026-12-16 (parent 01:09 Cairo): the retry loop reset the tree after the build and pushed the old file. Measured
on `match-channels-file` run 49670005072: `kept 0 built file(s) to re-send`, the content guard refused the push, and
the next attempt printed `the file is already on main - nothing to re-send` and exited 0. The build was never sent.

`test_a_snapshot_taken_after_the_commit_carries_nothing` is the regression: it is the order that shipped, and it
fails on it. The rest pin the three properties that make the carry safe - the build comes back byte for byte, an
empty or altered snapshot is refused instead of restoring nothing quietly, and the file in the tree before the push
is the file the run built.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, 'scripts', 'carry_the_build.py')


def git(cwd, *args):
    return subprocess.run(['git'] + list(args), cwd=cwd, capture_output=True, text=True)


def carry(cwd, *args):
    return subprocess.run([sys.executable, SCRIPT] + list(args), cwd=cwd, capture_output=True, text=True)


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


class Carry(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.work = make_repo(self.tmp)
        self.out = os.path.join(self.tmp, 'build-out')

    def build(self, body='{"updated":"built"}'):
        with open(os.path.join(self.work, 'match_channels.json'), 'w', encoding='utf-8') as f:
            f.write(body)
        git(self.work, 'add', '--', 'match_channels.json')

    def read(self, name='match_channels.json'):
        with open(os.path.join(self.work, name), encoding='utf-8') as f:
            return f.read()

    def test_a_snapshot_taken_after_the_commit_carries_nothing(self):
        """The order that shipped: stage, commit, then copy what the index changed - which is now nothing."""
        self.build()
        git(self.work, 'commit', '-qm', 'the build')
        r = carry(self.work, 'snapshot', '--out', self.out)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn('snapshotted 0 file(s)', r.stdout)
        with open(os.path.join(self.out, 'manifest.json'), encoding='utf-8') as f:
            doc = json.load(f)
        self.assertEqual(doc['count'], 0)

    def test_the_race_keeps_the_build_and_what_reaches_main_is_the_build(self):
        self.build()
        r = carry(self.work, 'snapshot', '--out', self.out)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('snapshotted 1 file(s)', r.stdout)
        git(self.work, 'commit', '-qm', 'the build')
        another_lane_pushes(self.work)
        # the retry, in the order the lane runs it: reset to the new tip, put the build back, stage it
        git(self.work, 'fetch', '-q', 'origin', 'main')
        git(self.work, 'reset', '-q', '--hard', 'origin/main')
        self.assertIn('"old"', self.read(), 'the reset did not take the tree back to the published file')
        r = carry(self.work, 'restore', '--from', self.out)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('restored and staged 1 file(s)', r.stdout)
        self.assertEqual(self.read(), '{"updated":"built"}')
        r = carry(self.work, 'verify', '--from', self.out)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('the tree holds all 1 file(s) this run built', r.stdout)
        git(self.work, 'commit', '-qm', 'the build, re-sent')
        pushed = git(self.work, 'push', '-q', 'origin', 'HEAD:main')
        self.assertEqual(pushed.returncode, 0, pushed.stderr)
        on_main = git(self.work, 'show', 'origin/main:match_channels.json').stdout
        self.assertEqual(on_main, '{"updated":"built"}')
        r = carry(self.work, 'verify', '--from', self.out, '--rev', 'origin/main', '--strict')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('1 of 1 built file(s) are on origin/main', r.stdout)

    def test_a_restore_with_no_build_is_refused_not_silently_empty(self):
        r = carry(self.work, 'restore', '--from', os.path.join(self.tmp, 'nothing-here'))
        self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
        self.assertIn('no build to restore', r.stdout)

    def test_a_snapshot_file_that_is_not_the_build_is_refused(self):
        self.build()
        carry(self.work, 'snapshot', '--out', self.out)
        with open(os.path.join(self.out, 'match_channels.json'), 'w', encoding='utf-8') as f:
            f.write('{"updated":"something else"}')
        r = carry(self.work, 'restore', '--from', self.out)
        self.assertEqual(r.returncode, 4, r.stdout + r.stderr)
        self.assertIn('are not the file this run built', r.stdout)

    def test_only_carries_the_paths_a_lane_names(self):
        self.build()
        with open(os.path.join(self.work, 'match_center.json'), 'w', encoding='utf-8') as f:
            f.write('{"rows":1}')
        git(self.work, 'add', '--', 'match_center.json')
        r = carry(self.work, 'snapshot', '--out', self.out, '--only', 'match_scorers.json', '--min', '0')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('match_scorers.json', r.stdout)
        doc = json.load(open(os.path.join(self.out, 'manifest.json'), encoding='utf-8'))
        self.assertEqual(list(doc['files']), [], 'a path the lane did not name was carried')

    def test_a_deletion_is_not_carried_back(self):
        os.remove(os.path.join(self.work, 'match_channels.json'))
        r = carry(self.work, 'snapshot', '--out', self.out, '--min', '0')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        with open(os.path.join(self.out, 'manifest.json'), encoding='utf-8') as f:
            doc = json.load(f)
        self.assertEqual(doc['files'], {}, 'a deletion was carried as if it were a build')

    def test_verify_names_the_file_the_tree_no_longer_holds(self):
        self.build()
        carry(self.work, 'snapshot', '--out', self.out)
        with open(os.path.join(self.work, 'match_channels.json'), 'w', encoding='utf-8') as f:
            f.write('{"updated":"replaced after the build"}')
        r = carry(self.work, 'verify', '--from', self.out)
        self.assertEqual(r.returncode, 5, r.stdout + r.stderr)
        self.assertIn('match_channels.json', r.stdout)
        self.assertIn('not what the push would send', r.stdout)


if __name__ == '__main__':
    unittest.main()
