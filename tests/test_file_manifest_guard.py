"""Two verdicts that must not be confused: a file the worker does not serve, and a worker that is not answering.

2026-12-08 (parent): the guard printed a count and a prescription, and both were wrong - it told the reader to add
two files to __LV_FILES that had been in it for hours. A count with no list cannot be checked; the list it compared
is what shows which side is stale.

2026-12-08 (parent 16:07 EET): from 11:34Z every refresh-stats and refresh-team-numbers run failed because the
worker answered 429 "error code: 1027" (Cloudflare's daily quota), and the build and the commit were skipped with it.
A worker that will not answer is not a data defect: the guard records the response and passes. Only a list the
worker actually returned can say a file is missing.
"""
import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest
import urllib.error
from contextlib import redirect_stdout
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(os.path.dirname(HERE), 'scripts', 'file_manifest_guard.py')


def load():
    spec = importlib.util.spec_from_file_location('file_manifest_guard_under_test', SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def http_error(code, body):
    return urllib.error.HTTPError('http://worker/v1/files', code, 'boom', {}, io.BytesIO(body.encode()))


class ManifestGuard(unittest.TestCase):
    def run_guard(self, served_files, repo_missing=None, repo_file_count=None, worker_raises=None,
                  repo_json=('a.json', 'b.json', 'c.json'), checkout=True, record_path=None):
        mod = load()
        served = {'files': [{'file': f} for f in served_files], 'repo_missing': repo_missing or []}
        if repo_file_count is not None:
            served['repo_file_count'] = repo_file_count
        with tempfile.TemporaryDirectory() as repo_dir:
            if checkout:
                os.mkdir(os.path.join(repo_dir, '.git'))
            for n in repo_json:
                with open(os.path.join(repo_dir, n), 'w') as f:
                    f.write('{}')
            calls = []

            def fake_get(url):
                calls.append(url)
                if url.endswith('/v1/files'):
                    if worker_raises is not None:
                        raise worker_raises
                    return served
                return ['a.json', 'b.json', 'c.json']

            out = io.StringIO()
            with mock.patch.object(mod, 'get', fake_get), \
                    mock.patch.object(sys, 'argv', (['x', '--repo-dir', repo_dir] +
                                                    (['--record-unserved', record_path] if record_path else []))), \
                    redirect_stdout(out):
                rc = mod.main()
        return rc, out.getvalue(), calls

    # --- a list the worker returned: the verdict is about files ---

    def test_all_served_passes(self):
        rc, out, _ = self.run_guard(['a.json', 'b.json', 'c.json'], repo_file_count=3)
        self.assertEqual(rc, 0, out)
        self.assertIn('not served 0', out)
        self.assertIn('the worker sees 3 repo files', out)
        self.assertIn('verdict: ok', out)

    def test_a_stale_worker_list_is_named_as_stale(self):
        # the 04:41Z shape: the worker saw 2 of the 3 repo files and the guard blamed the repo
        rc, out, _ = self.run_guard(['a.json', 'b.json'], repo_file_count=2)
        self.assertEqual(rc, 1, out)
        self.assertIn('disagree (2 vs 3)', out)
        self.assertIn('not about the repo', out)
        self.assertIn('verdict: manifest_mismatch', out)

    def test_a_missing_file_prints_the_list_it_compared(self):
        rc, out, _ = self.run_guard(['a.json', 'b.json'], repo_missing=['c.json'])
        self.assertEqual(rc, 1, out)
        # the names, not just the number
        self.assertIn('FAIL not served by the worker: c.json', out)
        self.assertIn('the worker reports 2 servable files: a.json, b.json', out)
        self.assertIn('verdict: manifest_mismatch', out)

    def test_an_unserved_file_is_recorded_and_the_cycle_continues(self):
        """Owner 2026-12-13 (parent): the failure lands on the file, not on the whole lane.

        Measured twice today (06:55Z and 07:13Z): competition_standings.refused.json is written by the standings lane
        and the worker does not serve it, and refresh-stats died before publishing anything - match_stats.json stood
        still for fifty minutes behind a file that is not its own. With --record-unserved the run records the file and
        publishes the rest; the verdict still says the file is not served.
        """
        with tempfile.TemporaryDirectory() as d:
            record = os.path.join(d, 'skipped.json')
            rc, out, _ = self.run_guard(['a.json', 'b.json'], repo_missing=['c.json'], record_path=record)
            self.assertEqual(rc, 0, out)
            self.assertIn('skipped_missing_from_worker', out)
            self.assertIn('the cycle continues', out)
            self.assertIn('manifest_mismatch', out, 'the verdict still names the file it could not publish')
            with open(record, encoding='utf-8') as fh:
                data = json.load(fh)
        self.assertEqual(['c.json'], data['skipped_missing_from_worker'])
        self.assertEqual(3, data['repo_files'])

    def test_without_the_flag_the_verdict_and_the_code_are_unchanged(self):
        rc, out, _ = self.run_guard(['a.json', 'b.json'], repo_missing=['c.json'])
        self.assertEqual(rc, 1, out)
        self.assertIn('verdict: manifest_mismatch', out)

    def test_the_repo_side_comes_from_the_checkout_and_costs_no_call(self):
        rc, out, calls = self.run_guard(['a.json', 'b.json', 'c.json'])
        self.assertEqual(rc, 0, out)
        self.assertIn('repo list from the checkout', out)
        self.assertEqual([c for c in calls if 'manifest.json' in c or 'api.github.com' in c], [])

    # --- no list: the verdict is about the worker, and it is NOT a pass ---
    # Owner 2026-12-16 13:14 Cairo reversed the 2026-12-08 reading. These three used to assert rc == 0
    # ("a worker that is down cannot publish the file this guard is protecting, so failing here protects
    # nothing"); they assert guard_verdict.UNMEASURED and the NOT A PASS line now, because a green line over
    # a comparison that never happened is how a served-vs-committed check ends up with no opinion.

    def test_the_quota_answer_is_not_a_pass(self):
        # the live response on 2026-12-08: HTTP 429 and Cloudflare's "error code: 1027"
        rc, out, _ = self.run_guard([], worker_raises=http_error(429, 'error code: 1027'))
        self.assertEqual(rc, 2, out)
        self.assertIn('NOT A PASS', out)
        self.assertIn('HTTP 429', out)
        self.assertIn('error code: 1027', out)
        self.assertIn('verdict: worker_unreachable', out)
        self.assertNotIn('manifest_mismatch', out)

    def test_a_server_error_is_not_a_pass_either(self):
        rc, out, _ = self.run_guard([], worker_raises=http_error(503, 'upstream down'))
        self.assertEqual(rc, 2, out)
        self.assertIn('NOT A PASS', out)
        self.assertIn('verdict: worker_unreachable', out)

    def test_no_answer_at_all_is_not_a_pass(self):
        rc, out, _ = self.run_guard([], worker_raises=urllib.error.URLError('timed out'))
        self.assertEqual(rc, 2, out)
        self.assertIn('NOT A PASS', out)
        self.assertIn('verdict: worker_unreachable', out)

    # --- the fallback repo side, when there is no checkout ---

    def test_outside_a_checkout_the_committed_manifest_is_the_repo_side(self):
        rc, out, calls = self.run_guard(['a.json', 'b.json', 'c.json'], checkout=False)
        self.assertEqual(rc, 0, out)
        self.assertIn('repo list from manifest.json', out)
        self.assertTrue(any('manifest.json' in c for c in calls))

    def test_a_manifest_that_is_not_a_list_is_a_failure_not_an_empty_repo(self):
        mod = load()
        with tempfile.TemporaryDirectory() as repo_dir:
            with open(os.path.join(repo_dir, 'a.json'), 'w') as f:
                f.write('{}')

            def fake_get(url):
                return {'files': [{'file': 'a.json'}]}

            out = io.StringIO()
            with mock.patch.object(mod, 'get', fake_get), \
                    mock.patch.object(sys, 'argv', ['x', '--repo-dir', repo_dir]), redirect_stdout(out):
                rc = mod.main()
        self.assertEqual(rc, 1, out.getvalue())
        self.assertIn('verdict: manifest_incomplete', out.getvalue())


if __name__ == '__main__':
    unittest.main()
