"""The publish guard's subject is a file this tree rebuilt, not a tree that is behind.

Owner 2026-12-08 (parent): the guards run at 10:59:53Z reported "health/baseline.json kept the live copy,
the local rebuild was a regression: files shrank (15 < 18)" on a checkout nobody had touched. The guard was
diffing the working tree against origin/main, so every lane push made untouched files look like a rebuild
that lost data - and it then rewrote them with origin/main's copy, in a tree where nothing had been rebuilt.
A guard that repairs a file nobody rebuilt is worse than no guard: the line it prints looks like a finding.

So the guard now reads the uncommitted set (what a rebuild actually leaves behind) and compares those files
with origin/main's copy, which is the rule it always meant. health/ is exempt as well: health.json,
baseline.json and history.json are the gate's own record, and "restoring" a newer baseline with an older one
is rewriting the measurement.

These tests build a real repository with a bare origin, because the guard's answer depends on git state.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
GUARD = os.path.join(ROOT, 'scripts', 'guard_regressions.py')


def git(args, cwd):
    return subprocess.run(['git'] + args, cwd=cwd, capture_output=True, text=True)


def make_origin(tmp):
    bare = os.path.join(tmp, 'origin.git')
    git(['init', '--bare', '-q', bare], tmp)
    git(['symbolic-ref', 'HEAD', 'refs/heads/main'], bare)
    work = os.path.join(tmp, 'work')
    git(['clone', '-q', bare, work], tmp)
    git(['config', 'user.email', 'guard@test'], work)
    git(['config', 'user.name', 'guard test'], work)
    git(['checkout', '-q', '-b', 'main'], work)
    return work


def write(work, rel, doc):
    path = os.path.join(work, rel)
    os.makedirs(os.path.dirname(path) or work, exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(doc, f)
    return path


def read(work, rel):
    with open(os.path.join(work, rel), encoding='utf-8') as f:
        return json.load(f)


def commit(work, msg):
    git(['add', '-A'], work)
    git(['commit', '-qm', msg], work)
    git(['push', '-q', 'origin', 'HEAD:main'], work)


def guard(work):
    r = subprocess.run([sys.executable, GUARD], cwd=work, capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr


FEED_V1 = {'updated_at': '2026-12-08T10:00:00Z',
           'items': [{'id': 1, 'name': 'one'}, {'id': 2, 'name': 'two'}]}
FEED_V2 = {'updated_at': '2026-12-08T11:00:00Z',
           'items': [{'id': 1, 'name': 'one'}, {'id': 2, 'name': 'two'}, {'id': 3, 'name': 'three'}]}


class ACheckoutThatIsBehind(unittest.TestCase):
    def _behind(self, tmp):
        work = make_origin(tmp)
        write(work, 'data/feed.json', FEED_V1)
        commit(work, 'v1')
        write(work, 'data/feed.json', FEED_V2)
        commit(work, 'v2')
        git(['reset', '-q', '--hard', 'HEAD~1'], work)
        return work

    def test_a_clean_checkout_checks_nothing_and_touches_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = self._behind(tmp)
            rc, out = guard(work)
            self.assertEqual(rc, 0)
            self.assertIn('nothing to check', out)
            self.assertNotIn('kept the live copy', out)
            self.assertEqual(read(work, 'data/feed.json')['items'], FEED_V1['items'],
                             'a file nobody rebuilt must not be restored from origin/main')

    def test_a_file_that_only_differs_because_main_moved_is_not_touched(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = self._behind(tmp)
            write(work, 'data/other.json', {'updated_at': '2026-12-08T11:30:00Z', 'items': []})
            rc, out = guard(work)
            self.assertEqual(rc, 0)
            self.assertNotIn('feed.json', out)
            self.assertEqual(read(work, 'data/feed.json')['items'], FEED_V1['items'])


class TheGateRecord(unittest.TestCase):
    def test_a_baseline_is_not_a_feed(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = make_origin(tmp)
            live = {'schema': 1, 'accepted_at': '2026-12-07T17:48:29Z',
                    'files': {'a.json': {'records': 9}, 'b.json': {'records': 4}}}
            write(work, 'health/baseline.json', live)
            commit(work, 'baseline')
            write(work, 'health/baseline.json', {'schema': 1, 'accepted_at': '2026-12-08T10:00:00Z',
                                                 'files': {'a.json': {'records': 9}}})
            rc, out = guard(work)
            self.assertEqual(rc, 0)
            self.assertNotIn('baseline.json kept the live copy', out)
            self.assertIn('nothing to check', out)
            self.assertEqual(len(read(work, 'health/baseline.json')['files']), 1,
                             'the gate record must be left exactly as the run wrote it')


class ARealRebuild(unittest.TestCase):
    def test_a_rebuild_that_drops_a_field_keeps_the_live_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = make_origin(tmp)
            write(work, 'data/feed.json', FEED_V2)
            commit(work, 'live')
            write(work, 'data/feed.json', {'updated_at': '2026-12-08T11:00:00Z', 'items': [{'id': 1}]})
            rc, out = guard(work)
            self.assertEqual(rc, 0)
            self.assertIn('data/feed.json kept the live copy', out)
            self.assertIn('shrank', out)
            self.assertEqual(read(work, 'data/feed.json')['items'], FEED_V2['items'],
                             'the live copy goes out instead of the regressed rebuild')


if __name__ == '__main__':
    unittest.main()
