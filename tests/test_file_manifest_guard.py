"""2026-12-08 (parent): the guard printed a count and a prescription, and both were wrong - it told the reader to
add two files to __LV_FILES that had been in it for hours. A count with no list cannot be checked; the list it
compared is what shows which side is stale."""
import importlib.util
import io
import os
import sys
import unittest
from contextlib import redirect_stdout
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(os.path.dirname(HERE), 'scripts', 'file_manifest_guard.py')


def load():
    spec = importlib.util.spec_from_file_location('file_manifest_guard_under_test', SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


REPO = [{'name': 'a.json', 'type': 'file'}, {'name': 'b.json', 'type': 'file'},
        {'name': 'c.json', 'type': 'file'}, {'name': 'notes.txt', 'type': 'file'}]


class ManifestGuard(unittest.TestCase):
    def run_guard(self, files, repo_missing=None, repo_file_count=None):
        mod = load()
        served = {'files': [{'file': f} for f in files], 'repo_missing': repo_missing or []}
        if repo_file_count is not None:
            served['repo_file_count'] = repo_file_count

        def fake_get(url):
            return served if url.endswith('/v1/files') else REPO

        out = io.StringIO()
        with mock.patch.object(mod, 'get', fake_get), mock.patch.object(sys, 'argv', ['x']), redirect_stdout(out):
            rc = mod.main()
        return rc, out.getvalue()

    def test_all_served_passes(self):
        rc, out = self.run_guard(['a.json', 'b.json', 'c.json'], repo_file_count=3)
        self.assertEqual(rc, 0, out)
        self.assertIn('not served 0', out)
        self.assertIn('the worker sees 3 repo files', out)

    def test_a_stale_worker_list_is_named_as_stale(self):
        # the 04:41Z shape: the worker saw 2 of the 3 repo files and the guard blamed the repo
        rc, out = self.run_guard(['a.json', 'b.json'], repo_file_count=2)
        self.assertEqual(rc, 1, out)
        self.assertIn('disagree (2 vs 3)', out)
        self.assertIn('not about the repo', out)

    def test_a_missing_file_prints_the_list_it_compared(self):
        rc, out = self.run_guard(['a.json', 'b.json'], repo_missing=['c.json'])
        self.assertEqual(rc, 1, out)
        # the names, not just the number
        self.assertIn('FAIL not served by the worker: c.json', out)
        self.assertIn('the worker reports 2 servable files: a.json, b.json', out)
        self.assertIn('c.json: the worker already lists it as repo_missing', out)
        # the prescription that was wrong is gone
        self.assertNotIn('add to __LV_FILES', out)

    def test_a_file_the_worker_never_names_is_distinguished(self):
        rc, out = self.run_guard(['a.json', 'b.json'])
        self.assertEqual(rc, 1, out)
        self.assertIn('c.json: the worker does not name it at all', out)


if __name__ == '__main__':
    unittest.main()
