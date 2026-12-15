"""A commit built on an older base must not delete what origin/main already carries.

Owner 2026-12-15 (parent): `d8a9346b6` was committed from a base older than the branch it landed on and reverted a
published registry patch - three channels left channels_frequencies.json and the run reported success. These cases
pin the guard to the two facts it has to tell apart: a removal nobody asked for, and a removal the commit names.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(os.path.dirname(HERE), 'scripts', 'guard_content_not_lost.py')


def git(cwd, *args):
    return subprocess.run(['git'] + list(args), cwd=cwd, capture_output=True, text=True)


class GuardContentNotLost(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        git(self.tmp, 'init', '-q')
        git(self.tmp, 'config', 'user.email', 't@example.invalid')
        git(self.tmp, 'config', 'user.name', 't')
        os.makedirs(os.path.join(self.tmp, 'scripts'), exist_ok=True)
        shutil.copy(SCRIPT, os.path.join(self.tmp, 'scripts', 'guard_content_not_lost.py'))

    def commit(self, doc, message):
        with open(os.path.join(self.tmp, 'reg.json'), 'w', encoding='utf-8') as fh:
            json.dump(doc, fh)
        git(self.tmp, 'add', '-A')
        git(self.tmp, 'commit', '-q', '-m', message)
        return git(self.tmp, 'rev-parse', 'HEAD').stdout.strip()

    def run_guard(self, base):
        return subprocess.run([sys.executable, os.path.join(self.tmp, 'scripts', 'guard_content_not_lost.py'),
                               '--base', base], cwd=self.tmp, capture_output=True, text=True)

    def test_a_dropped_row_is_refused_and_named(self):
        base = self.commit({'channels': [{'channel_id': 'a'}, {'channel_id': 'sporttv3'}]}, 'base')
        self.commit({'channels': [{'channel_id': 'a'}]}, 'hourly refresh')
        out = self.run_guard(base)
        self.assertEqual(1, out.returncode, out.stdout + out.stderr)
        self.assertIn('channel_id=sporttv3', out.stdout)
        self.assertIn('reg.json', out.stdout)
        self.assertIn('REFUSED', out.stdout)

    def test_a_removal_the_commit_names_is_allowed(self):
        base = self.commit({'channels': [{'channel_id': 'a'}, {'channel_id': 'sporttv3'}]}, 'base')
        self.commit({'channels': [{'channel_id': 'a'}]}, 'remove: sporttv3, the channel merged into sporttv1')
        out = self.run_guard(base)
        self.assertEqual(0, out.returncode, out.stdout + out.stderr)
        self.assertIn('the commit message says it removes them', out.stdout)

    def test_an_added_row_is_not_a_removal(self):
        base = self.commit({'channels': [{'channel_id': 'a'}]}, 'base')
        self.commit({'channels': [{'channel_id': 'a'}, {'channel_id': 'b'}]}, 'add b')
        out = self.run_guard(base)
        self.assertEqual(0, out.returncode, out.stdout + out.stderr)

    def test_a_base_that_cannot_be_read_is_not_a_pass(self):
        self.commit({'channels': [{'channel_id': 'a'}]}, 'base')
        out = self.run_guard('no-such-ref')
        self.assertEqual(1, out.returncode, out.stdout + out.stderr)
        self.assertIn('cannot prove nothing was lost', out.stdout)


if __name__ == '__main__':
    unittest.main()
