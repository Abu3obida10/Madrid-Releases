"""A stamp repair moves the stamp and nothing else, and refuses to invent a stamp for a file that has none."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import restamp


class RestampTest(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)
        self.path = os.path.join(self.d, 'doc.json')
        self.doc = {"schema": 4, "updated_at": "2026-12-07T06:54:25Z",
                    "matches": [{"key": "a|b", "note": "updated_at: not this one"}]}
        with open(self.path, 'w') as fh:
            json.dump(self.doc, fh, ensure_ascii=False, indent=2)

    def test_only_the_stamp_changes(self):
        with open(self.path) as fh:
            before = fh.read()
        restamp.restamp(self.path, 'updated_at', '2026-12-07T07:25:43Z')
        with open(self.path) as fh:
            after = fh.read()
        self.assertEqual(after.count('2026-12-07T07:25:43Z'), 1)
        self.assertEqual(after.replace('2026-12-07T07:25:43Z', '2026-12-07T06:54:25Z'), before)
        self.assertEqual(json.load(open(self.path))['updated_at'], '2026-12-07T07:25:43Z')

    def test_a_named_stamp_field_works_the_same(self):
        doc = {"generated_at": "2026-12-07T08:38:59+02:00", "rows": []}
        with open(self.path, 'w') as fh:
            json.dump(doc, fh, indent=1)
        restamp.restamp(self.path, 'generated_at', '2026-12-07T09:30:07+02:00')
        self.assertEqual(json.load(open(self.path))['generated_at'], '2026-12-07T09:30:07+02:00')

    def test_a_file_without_the_field_is_refused(self):
        with open(self.path, 'w') as fh:
            json.dump({"rows": []}, fh)
        r = subprocess.run([sys.executable, os.path.join(ROOT, 'scripts', 'restamp.py'), self.path,
                            '--stamp', '2026-12-07T07:25:43Z'], capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('carries no updated_at', r.stderr + r.stdout)


if __name__ == '__main__':
    unittest.main()
