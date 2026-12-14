"""A lost push race re-applies this lane's reads; it never puts an older copy of a shared file back.

Owner 2026-12-09 (parent): refresh-commentators.yml lost a race and restored its whole match_center.json on
top of the newer base - the stamp went from 00:22:48Z back to 23:46:29Z and 561 rows lost the team ids the
centre had just filled. These cases pin the fix: the base on disk keeps everything another lane wrote, the
commentator fields are the only thing that moves, and the workflow no longer carries the two shared files
across the reset.
"""
import json
import os
import re
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import commentator_job as J  # noqa: E402


class Replay(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.centre = os.path.join(self.dir, 'match_center.json')
        self.live = os.path.join(self.dir, 'match_live.json')
        # the winning base: newer stamp, the team ids the centre filled, a fresh score
        json.dump({'updated_at': '2026-12-09T00:22:48Z', 'matches': [
            {'match_key': 'K', 'home_fotmob_id': '103017', 'away_fotmob_id': '517894',
             'home_fotmob_id_source': 'map', 'score': {'home': 2, 'away': 1}}]}, open(self.centre, 'w'))
        json.dump({'updated_at': '2026-12-09T00:22:48Z', 'rows': [{'match_key': 'K', 'status': 'finished'}]},
                  open(self.live, 'w'))
        self.applied = os.path.join(self.dir, 'applied.json')
        json.dump({'schema': 'commentator-applied/1', 'written_at': '2026-12-09T00:30:00Z',
                   'centre': [{'match_key': 'K', 'commentator_ar': 'عصام الشوالي',
                               'commentator_read_at_utc': '2026-12-09T00:29:00Z'}],
                   'live': [{'match_key': 'K', 'commentator_ar': 'عصام الشوالي',
                             'commentator_read_at_utc': '2026-12-09T00:29:00Z'}]}, open(self.applied, 'w'))

    def test_the_newer_base_survives_and_only_the_commentator_moves(self):
        out = J.replay(self.applied, root=self.dir)
        doc = json.load(open(self.centre))
        row = doc['matches'][0]
        self.assertEqual(doc['updated_at'], '2026-12-09T00:22:48Z')
        self.assertEqual(row['home_fotmob_id'], '103017')
        self.assertEqual(row['away_fotmob_id'], '517894')
        self.assertEqual(row['home_fotmob_id_source'], 'map')
        self.assertEqual(row['score'], {'home': 2, 'away': 1})
        self.assertEqual(row['commentator_ar'], 'عصام الشوالي')
        self.assertEqual(row['commentator_read_at_utc'], '2026-12-09T00:29:00Z')
        # 2026-12-11 (parent): the header is the newest read the replay carries, not the instant the file was
        # written. `written_at` here is 00:30 and the newest row read is 00:29 - the read is the fact.
        self.assertEqual(doc['commentators_checked_at'], '2026-12-09T00:29:00Z')
        self.assertEqual(doc['commentators_checked_at'],
                         max(r.get('commentator_read_at_utc') or '' for r in doc['matches']))
        self.assertEqual(out['match_center.json'], 1)

    def test_the_live_file_keeps_its_own_fields_too(self):
        J.replay(self.applied, root=self.dir)
        doc = json.load(open(self.live))
        self.assertEqual(doc['updated_at'], '2026-12-09T00:22:48Z')
        self.assertEqual(doc['rows'][0]['status'], 'finished')
        self.assertEqual(doc['rows'][0]['commentator_ar'], 'عصام الشوالي')

    def test_the_workflow_does_not_carry_the_shared_files_across_the_reset(self):
        text = open(os.path.join(ROOT, '.github/workflows/refresh-commentators.yml'), encoding='utf-8').read()
        self.assertIn("grep -v -E '^(match_center|match_live)\\.json$'", text)
        self.assertIn('commentator_job.py --replay /tmp/commentator_applied.json', text)
        keep = [ln for ln in text.splitlines() if ln.strip().startswith('keep=$(git diff')]
        self.assertEqual(len(keep), 1)
        self.assertIn('grep -v', keep[0])


if __name__ == '__main__':
    unittest.main()
