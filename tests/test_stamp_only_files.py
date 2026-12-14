"""The per-file stamp rule: a stamp that moved over a body that did not is not a change (owner 2026-12-09).

The comparison used to be made per commit, so a commit carrying one real file passed a stamp-only file beside it.
These tests pin the three answers the rule has to keep apart - stamp moved over a still body (drop it), body moved
(keep it, whatever the stamp did), and a file the base does not carry (nothing to compare).
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import stamp_only_files as S  # noqa: E402


def write(path, doc):
    with open(path, 'w', encoding='utf-8') as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1)


class PerFile(unittest.TestCase):

    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)
        subprocess.run(['git', 'init', '-q', self.d], check=True)
        for key, val in (('user.email', 't@example.com'), ('user.name', 't')):
            subprocess.run(['git', '-C', self.d, 'config', key, val], check=True)
        self.path = os.path.join(self.d, 'match_channels.json')
        write(self.path, {'updated_at': '2026-12-09T00:00:00Z', 'matches': [{'id': 1}]})
        self._commit('one')

    def tearDown(self):
        subprocess.run(['rm', '-rf', self.d], check=False)

    def _commit(self, message):
        subprocess.run(['git', '-C', self.d, 'add', '-A'], check=True)
        subprocess.run(['git', '-C', self.d, 'commit', '-qm', message, '--allow-empty'], check=True)

    def _head(self):
        return json.load(open(self.path))

    def test_a_moved_stamp_over_a_still_body_is_stamp_only(self):
        write(self.path, {'updated_at': '2026-12-09T01:00:00Z', 'matches': [{'id': 1}]})
        self.assertEqual(S.scan(self.d), ['match_channels.json'])

    def test_a_changed_body_is_not_stamp_only(self):
        write(self.path, {'updated_at': '2026-12-09T01:00:00Z', 'matches': [{'id': 1}, {'id': 2}]})
        self.assertEqual(S.scan(self.d), [])

    def test_a_changed_body_under_a_frozen_stamp_is_not_this_rules_business(self):
        # the other direction belongs to the feed gate's stamp_frozen check, and this rule must not claim it
        write(self.path, {'updated_at': '2026-12-09T00:00:00Z', 'matches': [{'id': 1}, {'id': 2}]})
        self.assertEqual(S.scan(self.d), [])

    def test_a_new_file_has_nothing_to_compare(self):
        write(os.path.join(self.d, 'fresh.json'), {'updated_at': '2026-12-09T01:00:00Z', 'rows': []})
        self.assertEqual(S.scan(self.d), [])

    def test_drop_restores_the_file_so_the_commit_carries_only_real_changes(self):
        before = self._head()
        write(self.path, {'updated_at': '2026-12-09T01:00:00Z', 'matches': [{'id': 1}]})
        self.assertEqual(S.main(['--repo-dir', self.d, '--drop']), 0)
        self.assertEqual(self._head(), before)

    def test_check_refuses_the_commit(self):
        write(self.path, {'updated_at': '2026-12-09T01:00:00Z', 'matches': [{'id': 1}]})
        self.assertEqual(S.main(['--repo-dir', self.d, '--check']), 1)

    def test_clean_tree_says_so_and_exits_zero(self):
        self.assertEqual(S.main(['--repo-dir', self.d, '--check']), 0)

    def test_a_body_that_carries_no_stamp_is_not_called_stamp_only(self):
        self.assertFalse(S.is_stamp_only({'rows': [1]}, {'rows': [1]}))
