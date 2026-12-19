"""A file at HEAD that says `unpublished_local` is refused, and the gate says so by name."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, 'scripts', 'check_a_published_file_names_its_commit.py')


def tree(files):
    d = tempfile.mkdtemp()
    subprocess.run(['git', 'init', '-q', d], check=True)
    for name, body in files.items():
        with open(os.path.join(d, name), 'w', encoding='utf-8') as fh:
            json.dump(body, fh)
    subprocess.run(['git', '-C', d, 'add', '-A'], check=True)
    subprocess.run(['git', '-C', d, '-c', 'user.email=a@b', '-c', 'user.name=a', 'commit', '-qm', 'x'], check=True)
    return d


class APublishedFileNamesItsCommit(unittest.TestCase):
    def run_it(self, files):
        return subprocess.run([sys.executable, SCRIPT, '--root', tree(files)], capture_output=True, text=True)

    def test_unpublished_local_is_refused_by_name(self):
        done = self.run_it({'match_center.json': {'built_from_sha': None, 'built_from_sha_state': 'unpublished_local'}})
        self.assertEqual(1, done.returncode)
        self.assertIn('match_center.json', done.stdout)

    def test_on_a_remote_branch_passes(self):
        done = self.run_it({'match_channels.json': {'built_from_sha': 'a' * 40, 'built_from_sha_state': 'on_a_remote_branch'}})
        self.assertEqual(0, done.returncode, done.stdout)

    def test_a_file_that_names_no_commit_is_refused(self):
        # Owner 2026-12-19 (parent 21:00 EET): "الحارس يرفض أي ملف منشور من غير built_from_sha. الملف اللي مالوش
        # كاتب مش منشور، ده مجهول." Measured that evening: 47 of the 54 served files carried no build commit, so an
        # old served copy and a new one looked the same. The old rule skipped such a file, which is the rule this
        # test used to pin.
        done = self.run_it({'old.json': {'rows': []}})
        self.assertEqual(1, done.returncode)
        self.assertIn('old.json', done.stdout)
        self.assertIn('name no commit', done.stdout)


if __name__ == '__main__':
    unittest.main()


class OnlyTheFilesThisPushChanges(unittest.TestCase):
    """Owner 2026-12-18 (parent 12:14 Cairo): a push answers for the files it changes, not for the whole tree."""

    def test_an_old_bad_file_is_not_judged_when_this_push_does_not_touch_it(self):
        d = tree({'match_center.json': {'built_from_sha_state': 'unpublished_local', 'built_from_sha': 'b' * 40},
                  'other.json': {'rows': [], 'built_from_sha': 'c' * 40,
                                 'built_from_sha_state': 'on_a_remote_branch'}})
        subprocess.run(['git', '-C', d, 'update-ref', 'refs/remotes/origin/main', 'HEAD'], check=True)
        with open(os.path.join(d, 'other.json'), 'w', encoding='utf-8') as fh:
            json.dump({'rows': [1]}, fh)
        done = subprocess.run([sys.executable, SCRIPT, '--root', d, '--base', 'refs/remotes/origin/main'],
                              capture_output=True, text=True)
        self.assertEqual(0, done.returncode, done.stdout)
