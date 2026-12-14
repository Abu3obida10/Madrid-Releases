import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(os.path.dirname(HERE), 'scripts', 'assert_fresh.py')


def git(cwd, *args):
    return subprocess.run(['git'] + list(args), cwd=cwd, capture_output=True, text=True)


class AssertFresh(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def write(self, name, doc):
        p = os.path.join(self.tmp, name)
        with open(p, 'w', encoding='utf-8') as f:
            json.dump(doc, f)
        return p

    def run_guard(self, *args):
        return subprocess.run([sys.executable, SCRIPT] + list(args), capture_output=True, text=True)

    def test_a_moved_stamp_passes(self):
        f = self.write('a.json', {'generated_at': '2026-12-08T05:00:00Z'})
        before = os.path.join(self.tmp, 'before')
        with open(before, 'w', encoding='utf-8') as fh:
            fh.write('2026-12-08T04:00:00Z')
        r = self.run_guard('--file', f, '--key', 'generated_at', '--before', before)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('moved', r.stdout)

    def test_an_unchanged_stamp_fails(self):
        f = self.write('a.json', {'generated_at': '2026-12-08T05:00:00Z'})
        before = os.path.join(self.tmp, 'before')
        with open(before, 'w', encoding='utf-8') as fh:
            fh.write('2026-12-08T05:00:00Z')
        r = self.run_guard('--file', f, '--key', 'generated_at', '--before', before)
        self.assertEqual(r.returncode, 1)
        self.assertIn('unchanged', r.stdout)

    def test_a_missing_key_is_not_a_pass(self):
        f = self.write('a.json', {'schema': 1})
        r = self.run_guard('--file', f, '--key', 'generated_at', '--stamp')
        self.assertEqual(r.returncode, 0)
        self.assertEqual(r.stdout.strip(), '')

    def test_no_before_file_is_a_failure(self):
        f = self.write('a.json', {'generated_at': '2026-12-08T05:00:00Z'})
        r = self.run_guard('--file', f, '--key', 'generated_at', '--before', os.path.join(self.tmp, 'nope'))
        self.assertEqual(r.returncode, 1)
        self.assertIn('cannot be made', r.stdout)

    def test_a_dotted_key_reads_a_count(self):
        f = self.write('a.json', {'counts': {'resolved': 90}})
        r = self.run_guard('--file', f, '--key', 'counts.resolved', '--stamp')
        self.assertEqual(r.stdout.strip(), '90')


if __name__ == '__main__':
    unittest.main()


class AssertFreshCommitMode(unittest.TestCase):
    """2026-12-08 (parent): a rebuild that produces the same bytes must pass, and a push that does not carry the
    builder output must fail. The stamp comparison failed the first and could not tell the second."""

    def setUp(self):
        self.repo = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.repo, ignore_errors=True)
        git(self.repo, 'init', '-q')
        git(self.repo, 'config', 'user.email', 'bot@example.invalid')
        git(self.repo, 'config', 'user.name', 'bot')
        self.path = os.path.join(self.repo, 'fixture_365_ids.json')
        self.write({'generated_at': '2026-12-07T15:26:07Z', 'counts': {'fixtures': 161}})
        git(self.repo, 'add', 'fixture_365_ids.json')
        git(self.repo, 'commit', '-qm', 'one')

    def write(self, doc):
        with open(self.path, 'w', encoding='utf-8') as f:
            json.dump(doc, f)

    def guard(self, *args):
        return subprocess.run([sys.executable, SCRIPT] + list(args), cwd=self.repo,
                              capture_output=True, text=True)

    def test_an_unchanged_rebuild_passes(self):
        # the builder ran and produced exactly the bytes that are already committed: the stamp did not move
        self.write({'generated_at': '2026-12-07T15:26:07Z', 'counts': {'fixtures': 161}})
        r = self.guard('--file', 'fixture_365_ids.json', '--commit', 'HEAD')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('carries the builder output', r.stdout)

    def test_a_pushed_blob_that_is_not_the_builder_output_fails(self):
        # the working tree holds a new build, the commit does not carry it
        self.write({'generated_at': '2026-12-08T06:00:00Z', 'counts': {'fixtures': 161}})
        r = self.guard('--file', 'fixture_365_ids.json', '--commit', 'HEAD')
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn('differ from the builder output', r.stdout)

    def test_no_output_at_all_fails(self):
        os.remove(self.path)
        r = self.guard('--file', 'fixture_365_ids.json', '--commit', 'HEAD')
        self.assertEqual(r.returncode, 1)
        self.assertIn('produced no output', r.stdout)

    def test_a_file_the_commit_does_not_carry_fails(self):
        extra = os.path.join(self.repo, 'brand_new.json')
        with open(extra, 'w', encoding='utf-8') as f:
            json.dump({'a': 1}, f)
        r = self.guard('--file', 'brand_new.json', '--commit', 'HEAD')
        self.assertEqual(r.returncode, 1)
        self.assertIn('the push did not carry it', r.stdout)

    def test_a_directory_is_named_as_a_directory(self):
        os.mkdir(os.path.join(self.repo, 'match_details'))
        r = self.guard('--file', 'match_details', '--commit', 'HEAD')
        self.assertEqual(r.returncode, 1)
        self.assertIn('is a directory', r.stdout)
        self.assertNotIn('produced no output', r.stdout)
