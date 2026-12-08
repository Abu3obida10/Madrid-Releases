import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(os.path.dirname(HERE), 'scripts', 'assert_fresh.py')


class AssertFresh(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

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
