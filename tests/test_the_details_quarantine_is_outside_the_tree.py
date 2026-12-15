"""The details quarantine is outside the tracked tree, so a run never pushes rejected data and never blocks on it.

Owner 2026-12-15 (parent 20:01 Cairo): "the writer must not write inside the tree at all. The quarantine belongs
outside the tracked tree (a temp path or a gitignored folder), with a line in the log naming the file and its reason.
An orphan is not a product, so its place is not in a commit."

Measured on runs n566 (17:28Z) and n567 (17:59Z): both failed on the same line -
    match_details_orphan/2027_01_08_17_00_ys_102049_ys_101745.20261215T015636Z.json was written by this run and is
    not in the commit (untracked)
- so `match_details/index.json` stood at 12:46:48Z for over seven hours. The guard was right; the writer was wrong.

These cases pin the destination, not the archive's behaviour: the archive still never overwrites, still keeps two
different documents side by side, and the way back still reads the same directory it always did.
"""
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import resolve_duplicate_details as R  # noqa: E402
import rekey_orphan_match_details as K  # noqa: E402


class TheQuarantineIsOutsideTheTree(unittest.TestCase):
    def test_the_archive_is_not_the_tracked_directory(self):
        self.assertNotEqual(R.ARCHIVE.rstrip('/'), 'match_details_orphan')
        self.assertEqual(R.ARCHIVE, os.path.join('pipeline', 'orphan_details'))

    def test_the_way_back_reads_the_same_place_the_writer_writes(self):
        self.assertEqual(K.ARCHIVE, R.ARCHIVE)

    def test_the_destination_is_ignored_by_git(self):
        with tempfile.TemporaryDirectory() as d:
            probe = os.path.join(d, R.ARCHIVE, 'x.json')
            os.makedirs(os.path.dirname(probe), exist_ok=True)
            open(probe, 'w', encoding='utf-8').write('{}')
            out = subprocess.run(['git', 'check-ignore', '-q', os.path.join(R.ARCHIVE, 'x.json')],
                                 cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(0, out.returncode, '%s is not in .gitignore, so a run would still push rejected data'
                         % R.ARCHIVE)

    def test_the_workflow_no_longer_stages_the_quarantine(self):
        path = os.path.join(ROOT, '.github', 'workflows', 'refresh-match-details.yml')
        with open(path, encoding='utf-8') as fh:
            text = fh.read()
        self.assertNotIn('git add match_details_orphan', text)
        self.assertNotIn('git add pipeline/orphan_details', text)

    def test_an_archived_file_still_never_overwrites(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, 'match_details'))
            src = os.path.join(d, 'match_details', 'a.json')
            open(src, 'w', encoding='utf-8').write('{"one": 1}')
            where, how = R.archive(d, 'a.json', {'written_at': '2026-12-15T01:56:36Z'})
            self.assertEqual('archived', how)
            self.assertTrue(where.startswith(R.ARCHIVE))
            self.assertTrue(os.path.exists(os.path.join(d, R.ARCHIVE, 'a.json')))
            open(src, 'w', encoding='utf-8').write('{"two": 2}')
            where2, how2 = R.archive(d, 'a.json', {'written_at': '2026-12-15T02:00:00Z'})
            self.assertEqual('archived', how2)
            self.assertNotEqual(where, where2, 'two different documents under one name must not overwrite each other')


if __name__ == '__main__':
    unittest.main()
