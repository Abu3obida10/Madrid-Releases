#!/usr/bin/env python3
"""built_from_sha names a commit a reader can look up, or says it does not.

Owner 2026-12-18 (parent 04:07 Cairo): the published match_center.json at 02:04Z named
`4c6baf23c940799baa289f29aae63d987fde4851`, which is on no branch in origin - the centre lane commits on the runner
to rebuild, and that commit dies with the runner. A sha nobody can resolve is worse than none.
"""
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import feed_stamp  # noqa: E402


def _run(cwd, *args):
    subprocess.run(args, cwd=cwd, check=True, capture_output=True)


class TheShaIsResolvable(unittest.TestCase):
    def test_a_commit_only_on_this_machine_is_not_named(self):
        with tempfile.TemporaryDirectory() as tmp:
            _run(tmp, 'git', 'init', '-q', '-b', 'main')
            _run(tmp, 'git', 'config', 'user.email', 'a@b.c')
            _run(tmp, 'git', 'config', 'user.name', 't')
            open(os.path.join(tmp, 'f'), 'w').write('1')
            _run(tmp, 'git', 'add', 'f')
            _run(tmp, 'git', 'commit', '-qm', 'one')
            # no remote at all: nothing on this machine is published
            self.assertIsNone(feed_stamp.code_sha(tmp))

    def test_a_commit_on_a_remote_branch_is_named(self):
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as remote:
            _run(remote, 'git', 'init', '-q', '--bare')
            _run(tmp, 'git', 'init', '-q', '-b', 'main')
            _run(tmp, 'git', 'config', 'user.email', 'a@b.c')
            _run(tmp, 'git', 'config', 'user.name', 't')
            open(os.path.join(tmp, 'f'), 'w').write('1')
            _run(tmp, 'git', 'add', 'f')
            _run(tmp, 'git', 'commit', '-qm', 'one')
            _run(tmp, 'git', 'remote', 'add', 'origin', remote)
            _run(tmp, 'git', 'push', '-q', 'origin', 'main')
            _run(tmp, 'git', 'fetch', '-q', 'origin')
            head = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=tmp, text=True).strip()
            self.assertEqual(head, feed_stamp.code_sha(tmp))

    def test_a_local_commit_ahead_of_the_remote_is_not_named(self):
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as remote:
            _run(remote, 'git', 'init', '-q', '--bare')
            _run(tmp, 'git', 'init', '-q', '-b', 'main')
            _run(tmp, 'git', 'config', 'user.email', 'a@b.c')
            _run(tmp, 'git', 'config', 'user.name', 't')
            open(os.path.join(tmp, 'f'), 'w').write('1')
            _run(tmp, 'git', 'add', 'f')
            _run(tmp, 'git', 'commit', '-qm', 'one')
            _run(tmp, 'git', 'remote', 'add', 'origin', remote)
            _run(tmp, 'git', 'push', '-q', 'origin', 'main')
            _run(tmp, 'git', 'fetch', '-q', 'origin')
            open(os.path.join(tmp, 'f'), 'w').write('2')
            _run(tmp, 'git', 'commit', '-qam', 'two')
            self.assertIsNone(feed_stamp.code_sha(tmp))


if __name__ == '__main__':
    unittest.main()
