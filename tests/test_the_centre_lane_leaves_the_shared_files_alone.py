#!/usr/bin/env python3
"""The centre lane publishes the centre, and leaves the files other lanes also write alone.

Owner 2026-12-18 (parent 06:45 EET). Run 50223822466 died on

    CONFLICT (content): Merge conflict in health/write_attempts/match_satellite_verified.json
    CONFLICT (content): Merge conflict in state.json
    rebuild needed: origin/main is 5 commit(s) ahead

five times, and the centre stayed at 2026-12-18T03:49:13Z. Both paths are written by this lane's `make_state.py`
AND by other lanes, so every rebase of a commit that carries them conflicts - and a commit that always conflicts is
a publish that never happens. `match-channels-file.yml` reached the same conclusion on 2026-12-11 (run 48777632534)
and keeps both in its SHARED list.

The rule this test holds: a path this lane does not own is neither staged nor verified, and it is put back from HEAD
so the tree that reaches `push.sh` is clean - because `push.sh` refuses a dirty tree, and a restore that only
un-stages would trade a rebase conflict for `refusing to push: uncommitted: state.json`.
"""
import os
import re
import subprocess
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CENTRE = os.path.join(ROOT, '.github', 'workflows', 'refresh-centre.yml')
SHARED = ('state.json', 'health/write_attempts')


def _text():
    with open(CENTRE, encoding='utf-8') as f:
        return f.read()


def _commands(text):
    """The run: lines only, with the comments stripped - a path named in a comment stages nothing."""
    return [ln for ln in text.splitlines() if not ln.strip().startswith('#')]


class TheCentreLaneLeavesTheSharedFilesAlone(unittest.TestCase):
    def test_no_git_add_line_stages_a_shared_path(self):
        bad = [ln.strip() for ln in _commands(_text())
               if 'git add' in ln and not ln.strip().startswith('#')
               and any(p in ln for p in SHARED)]
        self.assertEqual(bad, [], 'the centre lane stages a path it does not own: %r' % (bad,))

    def test_the_shared_paths_are_put_back_from_head(self):
        restores = [ln for ln in _commands(_text()) if 'git restore --source=HEAD' in ln]
        self.assertTrue(restores, 'the centre lane no longer restores the shared paths')
        joined = ' '.join(restores)
        for path in SHARED:
            self.assertIn(path, joined, 'the restore does not name %s' % path)

    def test_the_publish_check_does_not_claim_state_json(self):
        verify = [ln for ln in _commands(_text()) if 'push_verify.py' in ln]
        self.assertTrue(verify)
        for ln in verify:
            self.assertNotIn('state.json', ln,
                             'push_verify still checks a file this lane no longer commits: %s' % ln.strip())

    def test_a_tree_holding_them_is_clean_after_the_restore(self):
        with tempfile.TemporaryDirectory() as root:
            run = lambda *a: subprocess.run(a, cwd=root, check=True, capture_output=True, text=True)
            run('git', 'init', '-q')
            run('git', 'config', 'user.email', 't@example.com')
            run('git', 'config', 'user.name', 't')
            os.makedirs(os.path.join(root, 'health', 'write_attempts'))
            for path, body in (('state.json', '{"files": 1}'),
                               ('health/write_attempts/match_satellite_verified.json', '{"bytes": 1}'),
                               ('match_center.json', '{"matches": []}')):
                with open(os.path.join(root, path), 'w', encoding='utf-8') as f:
                    f.write(body)
            run('git', 'add', '-A')
            run('git', 'commit', '-qm', 'base')
            # a cycle writes all three and stages everything, the way the lane's `git add -A -- health data` does
            for path, body in (('state.json', '{"files": 2}'),
                               ('health/write_attempts/match_satellite_verified.json', '{"bytes": 2}'),
                               ('match_center.json', '{"matches": [1]}')):
                with open(os.path.join(root, path), 'w', encoding='utf-8') as f:
                    f.write(body)
            run('git', 'add', '-A')
            run('git', 'restore', '--source=HEAD', '--staged', '--worktree', '--', *SHARED)
            dirty = subprocess.run(['git', 'status', '--porcelain', '--untracked-files=no'],
                                   cwd=root, capture_output=True, text=True).stdout
            self.assertEqual(dirty.strip(), 'M  match_center.json',
                             'the tree is not what push.sh accepts: %r' % (dirty,))


if __name__ == '__main__':
    unittest.main()
