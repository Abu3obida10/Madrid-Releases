"""The stamp audit reads generated_at, and it covers the files the leak happened in.

2026-12-10: the audit had to be able to fail, and to cover the directory the leak was in.

Measured on main the same day: the audit's marker() read only updated/updated_at, while feed_stamp.body() also
strips generated_at - so data/filgoal_match_pages.json, data/fixture_365_ids.json and data/score_backfill.json, whose
only stamp is generated_at, were files whose stamp the audit could not see. And the audited set was the published
eight, while every stamp-only commit measured sat in data/. A checker that cannot see the field and does not cover
the directory reports zero and means nothing.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import stamp_audit  # noqa: E402
import stamp_full_audit  # noqa: E402


class TheMarkerIsTheFieldsBodyStrips(unittest.TestCase):
    def test_a_file_whose_only_stamp_is_generated_at_has_a_marker(self):
        self.assertEqual(stamp_audit.marker({'generated_at': '2026-12-10T00:07:49Z', 'rows': []}),
                         '2026-12-10T00:07:49Z')

    def test_updated_at_still_wins_when_both_are_present(self):
        self.assertEqual(stamp_audit.marker({'updated_at': 'B', 'generated_at': 'A'}), 'B')

    def test_a_file_with_no_stamp_has_none(self):
        self.assertEqual(stamp_audit.marker({'rows': []}), '')


class TheAuditedSetIncludesTheDataDirectory(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        os.makedirs(os.path.join(self.dir, 'data'))

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def _write(self, name, doc):
        with open(os.path.join(self.dir, 'data', name), 'w', encoding='utf-8') as fh:
            json.dump(doc, fh)

    def test_a_stamped_data_file_is_in_scope_and_an_unstamped_one_is_not(self):
        self._write('stamped.json', {'generated_at': '2026-12-10T00:00:00Z', 'rows': [1]})
        self._write('plain.json', {'rows': [1]})
        self.assertEqual(stamp_audit.stamped_data_files(self.dir), ['data/stamped.json'])


class ACheckerThatCannotFailIsAPage(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self._git('init', '-q')
        self._git('config', 'user.email', 't@example.invalid')
        self._git('config', 'user.name', 't')
        self.path = os.path.join(self.dir, 'data', 'stamped.json')
        os.makedirs(os.path.dirname(self.path))

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def _git(self, *args):
        subprocess.run(('git', '-C', self.dir) + args, check=True, capture_output=True)

    def _commit(self, stamp, rows):
        with open(self.path, 'w', encoding='utf-8') as fh:
            json.dump({'generated_at': stamp, 'rows': rows}, fh)
        self._git('add', '-A')
        self._git('commit', '-qm', 'c %s' % stamp)

    def _run(self, *extra):
        argv = sys.argv
        sys.argv = ['stamp_full_audit.py', '--dir', self.dir, '--rev', 'HEAD', '--full',
                    '--files', 'data/stamped.json', '--no-watermark', '--quiet',
                    '--report', os.path.join(self.dir, 'report.json'),
                    '--watermark', os.path.join(self.dir, 'wm.json')] + list(extra)
        try:
            return stamp_full_audit.main()
        finally:
            sys.argv = argv

    def test_a_stamp_that_moved_over_a_still_body_fails_the_run(self):
        self._commit('2026-12-10T00:00:00Z', [1])
        self._commit('2026-12-10T00:05:00Z', [1])       # only the stamp moved
        self.assertEqual(self._run(), 1)
        report = json.load(open(os.path.join(self.dir, 'report.json'), encoding='utf-8'))
        self.assertEqual(report['finding_count'], 1)
        self.assertEqual(report['findings'][0]['direction'], 'stamp moved with no body change')

    def test_report_only_keeps_the_old_behaviour_for_a_caller_that_only_wants_the_page(self):
        self._commit('2026-12-10T00:00:00Z', [1])
        self._commit('2026-12-10T00:05:00Z', [1])
        self.assertEqual(self._run('--report-only'), 0)
        report = json.load(open(os.path.join(self.dir, 'report.json'), encoding='utf-8'))
        self.assertEqual(report['finding_count'], 1)

    def test_a_real_change_is_not_a_finding(self):
        self._commit('2026-12-10T00:00:00Z', [1])
        self._commit('2026-12-10T00:05:00Z', [1, 2])   # body and stamp both moved
        self.assertEqual(self._run(), 0)


if __name__ == '__main__':
    unittest.main()
