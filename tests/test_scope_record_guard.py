"""A write of the generated file without its record is the defect; this fails on the write, not on the file.

The case is real: 330850df3 rewrote match_channels.json at 05:12Z and wrote no scope record, the next run's
filter deleted 382 rows, and the platform guard refused the publish. Every test here is a git repo, because
the rule is about commits and nothing else in the tree can answer it.
"""
import os
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import scope_record_guard as G  # noqa: E402


def git(repo, *args):
    return subprocess.run(['git', '-C', repo] + list(args), capture_output=True, text=True)


class ARepo(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = self.tmp.name
        git(self.repo, 'init', '-q')
        git(self.repo, 'config', 'user.name', 'test')
        git(self.repo, 'config', 'user.email', 'test@local')
        os.makedirs(os.path.join(self.repo, 'data'))
        self.write('match_channels.json', '{}')
        self.write(os.path.join('data', 'scope_dropped_channels.json'), '{}')
        self.commit('start')

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, rel, text):
        path = os.path.join(self.repo, rel)
        os.makedirs(os.path.dirname(path) or self.repo, exist_ok=True)
        with open(path, 'w', encoding='utf-8') as fh:
            fh.write(text)

    def commit(self, msg):
        git(self.repo, 'add', '-A')
        git(self.repo, 'commit', '-q', '-m', msg)

    def bad(self):
        return G.offenders(G.commits(self.repo, 60))


class TestTheRule(ARepo):
    def test_a_write_with_its_record_passes(self):
        self.write('match_channels.json', '{"a": 1}')
        self.write(os.path.join('data', 'scope_dropped_channels.json'), '{"rows": []}')
        self.commit('merge: the generated file and what it dropped')
        self.assertEqual(self.bad(), [])

    def test_a_write_without_its_record_is_named(self):
        self.write('match_channels.json', '{"a": 2}')
        self.commit('backfill: wrote the file directly')
        bad = self.bad()
        self.assertEqual(len(bad), 1)
        self.assertIn('data/scope_dropped_channels.json', bad[0][3])
        self.assertIn('backfill', bad[0][2])

    def test_the_record_alone_is_not_a_write(self):
        self.write(os.path.join('data', 'scope_dropped_channels.json'), '{"rows": [1]}')
        self.commit('scope: record only')
        self.assertEqual(self.bad(), [])

    def test_an_unrelated_commit_is_not_a_write(self):
        self.write('scripts/other.py', 'x = 1\n')
        self.commit('other: unrelated')
        self.assertEqual(self.bad(), [])

    def test_a_stamp_commit_is_not_a_writer(self):
        self.write('match_channels.json', '{"a": 3}')
        self.commit('cycle-stamp: lanes stamped from the files they published')
        self.assertEqual(self.bad(), [])

    def test_the_command_fails_and_prints_the_commit(self):
        self.write('match_channels.json', '{"a": 4}')
        self.commit('backfill: wrote the file directly')
        rc = G.main(['--repo', self.repo, '--minutes', '60'])
        self.assertEqual(rc, 1)

    def test_the_command_passes_on_a_clean_window(self):
        self.write('match_channels.json', '{"a": 5}')
        self.write(os.path.join('data', 'scope_dropped_channels.json'), '{"rows": []}')
        self.commit('merge: both files')
        self.assertEqual(G.main(['--repo', self.repo, '--minutes', '60']), 0)


if __name__ == '__main__':
    unittest.main()
