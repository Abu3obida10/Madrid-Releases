"""2026-12-08 (parent): push_verify was handed `match_details`, a directory, and failed six times in eleven
hours with `pushed <hash>  built absent` - a message that reads as "a merge changed a generated file" when the
truth was that open() cannot read a directory and `git show <commit>:<dir>` prints the tree listing. The guard
must say what it is, by name, instead of comparing a directory to a file."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(os.path.dirname(HERE), 'scripts', 'push_verify.py')


class PushVerifyRejectsADirectory(unittest.TestCase):
    def setUp(self):
        self.repo = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.repo, ignore_errors=True)
        subprocess.run(['git', 'init', '-q'], cwd=self.repo, check=True)
        subprocess.run(['git', 'config', 'user.email', 'bot@example.invalid'], cwd=self.repo, check=True)
        subprocess.run(['git', 'config', 'user.name', 'bot'], cwd=self.repo, check=True)
        os.mkdir(os.path.join(self.repo, 'match_details'))
        with open(os.path.join(self.repo, 'match_details', 'index.json'), 'w', encoding='utf-8') as f:
            f.write('{"rows": []}')
        with open(os.path.join(self.repo, 'state.json'), 'w', encoding='utf-8') as f:
            f.write('{"ok": true}')
        subprocess.run(['git', 'add', '-A'], cwd=self.repo, check=True)
        subprocess.run(['git', 'commit', '-qm', 'one'], cwd=self.repo, check=True)

    def run_guard(self, *files):
        return subprocess.run([sys.executable, SCRIPT, '--files'] + list(files), cwd=self.repo,
                              capture_output=True, text=True)

    def test_a_directory_is_refused_by_name(self):
        r = self.run_guard('match_details', 'state.json')
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn('this guard compares files, not directories', r.stdout)
        self.assertIn('match_details', r.stdout)
        self.assertIn('index.json', r.stdout)
        # the old message was the defect: it blamed a merge for a path the guard could not read
        self.assertNotIn('built absent', r.stdout)
        self.assertNotIn('A merge changed a generated file', r.stdout)

    def test_the_file_inside_the_directory_passes(self):
        r = self.run_guard('match_details/index.json', 'state.json')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('push verify ok: 2 file(s)', r.stdout)


if __name__ == '__main__':
    unittest.main()
