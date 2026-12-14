"""The audit that does not depend on a lane run.

Owner 2026-12-09 (parent): the gate's stamp audit walks `RUN_SHA^..HEAD`, so a commit that lands between two lane
runs and is never the newest in any window is audited zero times. On 2026-12-08 two match_channels commits wrote a
new body under a stamp frozen at 22:20:32Z, and the next gate runs walked 0 commits of that file and said OK.

These tests hold the shape of the fix: a real git repo, three commits, both directions of lie found, and a second
run that reports nothing because the watermark moved past them.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPT = os.path.join(ROOT, 'scripts', 'stamp_full_audit.py')


def _git(d, *args):
    return subprocess.check_output(('git', '-C', d) + args, stderr=subprocess.STDOUT).decode()


class StampFullAuditFindsBothDirections(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix='stampaudit-')
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        _git(self.dir, 'init', '-q')
        _git(self.dir, 'config', 'user.name', 't')
        _git(self.dir, 'config', 'user.email', 't@example.com')
        self.wm = os.path.join(self.dir, 'health', 'watermark.json')
        self.report = os.path.join(self.dir, 'health', 'report.json')

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def write(self, doc, message):
        with open(os.path.join(self.dir, 'match_channels.json'), 'w', encoding='utf-8') as fh:
            json.dump(doc, fh, ensure_ascii=False)
        _git(self.dir, 'add', '-A')
        _git(self.dir, 'commit', '-q', '-m', message)
        return _git(self.dir, 'rev-parse', 'HEAD').strip()

    def run_audit(self):
        # 2026-12-10: the audit used to report and never fail - that was the contract this helper asserted. A
        # checker that cannot fail is a page, not a guard, and this one ran every 30 minutes with continue-on-error
        # on top. The exit code now carries the verdict, so the helper asks for the report explicitly
        # (--report-only) and the verdict is checked where it is the subject.
        p = subprocess.run([sys.executable, SCRIPT, '--dir', self.dir, '--rev', 'HEAD',
                            '--watermark', self.wm, '--report', self.report, '--report-only',
                            '--seed', '2000-01-01T00:00:00Z', '--files', 'match_channels.json'],
                           capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, 'the report-only run must not fail: %s' % p.stderr)
        with open(self.report, encoding='utf-8') as fh:
            return json.load(fh)

    def test_a_body_that_moved_under_a_frozen_stamp_is_named_with_its_rows(self):
        first = self.write({'updated_at': '2026-12-08T22:20:32Z',
                            'matches': [{'key': 'a', 'pairs': 1}]}, 'one row')
        # body changes, stamp does not move: the lie a caching reader cannot see
        second = self.write({'updated_at': '2026-12-08T22:20:32Z',
                             'matches': [{'key': 'a', 'pairs': 2}]}, 'pairs changed under a frozen stamp')
        r = self.run_audit()
        self.assertEqual(r['finding_count'], 1, json.dumps(r['findings'], ensure_ascii=False))
        f = r['findings'][0]
        self.assertEqual(f['direction'], 'body changed under an unmoved stamp')
        self.assertEqual((f['from']['sha'], f['to']['sha']), (first, second))
        self.assertEqual((f['rows']['from'], f['rows']['to']), (1, 1), 'rows answer 3 changed or 900')
        self.assertIn('pairs', f['detail'])

    def test_a_stamp_that_moved_over_an_identical_body_is_named(self):
        self.write({'updated_at': '2026-12-08T22:20:32Z', 'matches': [{'key': 'a'}]}, 'one row')
        second = self.write({'updated_at': '2026-12-08T23:20:32Z', 'matches': [{'key': 'a'}]}, 're-stamp only')
        r = self.run_audit()
        self.assertEqual([f['direction'] for f in r['findings']], ['stamp moved with no body change'])
        self.assertEqual(r['findings'][0]['to']['sha'], second)
        self.assertEqual(r['findings'][0]['stamp'],
                         {'from': '2026-12-08T22:20:32Z', 'to': '2026-12-08T23:20:32Z'})

    def test_the_watermark_stops_the_second_run_from_reporting_them_again(self):
        self.write({'updated_at': '2026-12-08T22:20:32Z', 'matches': [{'key': 'a', 'pairs': 1}]}, 'one row')
        self.write({'updated_at': '2026-12-08T22:20:32Z', 'matches': [{'key': 'a', 'pairs': 2}]}, 'body only')
        first = self.run_audit()
        self.assertEqual(first['finding_count'], 1)
        self.assertTrue(os.path.exists(self.wm))
        again = self.run_audit()
        self.assertEqual(again['finding_count'], 0, 'a watermark that re-reports is a report nobody reads')
        self.assertEqual(again['documents'], 0)

    def test_a_new_commit_after_the_watermark_is_still_walked(self):
        self.write({'updated_at': '2026-12-08T22:20:32Z', 'matches': [{'key': 'a'}]}, 'one row')
        self.run_audit()
        # a lie that lands after the watermark: the case the gate's span never covers
        self.write({'updated_at': '2026-12-08T22:20:32Z', 'matches': [{'key': 'a', 'pairs': 9}]}, 'late body change')
        r = self.run_audit()
        self.assertEqual(r['finding_count'], 1, 'the run after the watermark must still catch a new lie')
        self.assertEqual(r['findings'][0]['direction'], 'body changed under an unmoved stamp')


class TheWatermarkOnlyMovesWhenSomethingWasWalked(unittest.TestCase):
    """Owner 2026-12-09 (parent): 48 commits a day is a commit-noise problem wearing the watermark's clothes.

    A run that walked no document must leave the file byte-identical, so the workflow's
    `git diff --cached --quiet` guard finds nothing to commit. A run that walked a commit must advance it, even
    when the commit was clean, or the next run walks it again for ever.
    """

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix='stampaudit-')
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        _git(self.dir, 'init', '-q')
        _git(self.dir, 'config', 'user.name', 't')
        _git(self.dir, 'config', 'user.email', 't@example.com')
        self.wm = os.path.join(self.dir, 'health', 'watermark.json')
        self.report = os.path.join(self.dir, 'health', 'report.json')

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def write(self, doc, message):
        with open(os.path.join(self.dir, 'match_channels.json'), 'w', encoding='utf-8') as fh:
            json.dump(doc, fh, ensure_ascii=False)
        _git(self.dir, 'add', '-A')
        _git(self.dir, 'commit', '-q', '-m', message)
        return _git(self.dir, 'rev-parse', 'HEAD').strip()

    def run_audit(self):
        p = subprocess.run([sys.executable, SCRIPT, '--dir', self.dir, '--rev', 'HEAD',
                            '--watermark', self.wm, '--report', self.report,
                            '--seed', '2000-01-01T00:00:00Z', '--files', 'match_channels.json'],
                           capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        with open(self.report, encoding='utf-8') as fh:
            return json.load(fh)

    def test_a_quiet_run_leaves_the_watermark_byte_identical(self):
        self.write({'updated_at': '2026-12-08T22:20:32Z', 'matches': [{'key': 'a'}]}, 'one row')
        self.run_audit()
        with open(self.wm, 'rb') as fh:
            before = fh.read()
        r = self.run_audit()
        self.assertEqual(r['documents'], 0)
        self.assertFalse(r['watermark_written'], 'nothing was walked, so nothing is recorded')
        with open(self.wm, 'rb') as fh:
            self.assertEqual(fh.read(), before, 'a quiet run must not rewrite the file: that is a commit every 30 min')

    def test_a_clean_commit_still_advances_the_watermark(self):
        self.write({'updated_at': '2026-12-08T22:20:32Z', 'matches': [{'key': 'a'}]}, 'one row')
        self.run_audit()
        second = self.write({'updated_at': '2026-12-08T23:20:32Z', 'matches': [{'key': 'a', 'pairs': 2}]},
                            'clean change: body and stamp both move')
        r = self.run_audit()
        self.assertEqual(r['finding_count'], 0, 'both moved, so there is no lie')
        self.assertTrue(r['watermark_written'])
        with open(self.wm, encoding='utf-8') as fh:
            self.assertEqual(json.load(fh)['files']['match_channels.json']['sha'], second)


if __name__ == '__main__':
    unittest.main()
