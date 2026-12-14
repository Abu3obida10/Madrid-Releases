"""A replay of a few reads may not write a file-wide header derived from those few reads.

Pipeline parent 2026-12-13. Measured on the served file: `commentators_checked_at 2026-12-12T20:54:53Z` and
`commentators_rows_read 2` on a match_center.json where 517 rows carried a `commentator_read_at_utc` and the
newest of them was `2026-12-12T10:04:48Z`. The header was computed inside `replay()` from the rows the applied
file carried - two of them - and then written onto the whole file, so it claimed a check ten hours newer than any
read the file could show, and it said two rows had been read when hundreds had.

The header is a fact about the file, so it is derived from the file after the rows land. These cases pin that:
a replay that carries one read leaves the header equal to the newest stamp the merged file holds.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import commentator_job as J  # noqa: E402


class TheReplayHeaderCoversTheFileNotTheRun(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.centre = os.path.join(self.dir, 'match_center.json')
        self.live = os.path.join(self.dir, 'match_live.json')
        json.dump({'updated_at': '2026-12-12T21:39:43Z', 'matches': [
            {'match_key': 'A', 'commentator_ar': 'فارس عوض',
             'commentator_read_at_utc': '2026-12-12T09:00:00Z'},
            {'match_key': 'B', 'commentator_ar': 'علي محمد علي',
             'commentator_read_at_utc': '2026-12-12T10:04:48Z'},
            {'match_key': 'C'},
        ]}, open(self.centre, 'w'))
        json.dump({'updated_at': '2026-12-12T21:39:43Z', 'rows': []}, open(self.live, 'w'))
        self.applied = os.path.join(self.dir, 'applied.json')
        json.dump({'schema': 'commentator-applied/1', 'written_at': '2026-12-12T20:54:53Z',
                   'centre': [{'match_key': 'A', 'commentator_read_at_utc': '2026-12-12T20:54:53Z'}],
                   'live': []}, open(self.applied, 'w'))

    def test_the_header_is_the_newest_stamp_in_the_merged_file(self):
        J.replay(self.applied, root=self.dir)
        doc = json.load(open(self.centre))
        self.assertEqual(doc['commentators_checked_at'], '2026-12-12T20:54:53Z')
        self.assertEqual(doc['commentators_rows_read'], 2,
                         'both stamped rows in the file count, not just the one this run carried')
        self.assertEqual(doc['commentators_rows_named'], 2)

    def test_a_replay_never_claims_more_rows_than_the_file_holds(self):
        J.replay(self.applied, root=self.dir)
        doc = json.load(open(self.centre))
        stamps = [r.get('commentator_read_at_utc') for r in doc['matches'] if r.get('commentator_read_at_utc')]
        self.assertEqual(doc['commentators_rows_read'], len(stamps))
        self.assertEqual(doc['commentators_checked_at'], max(stamps))
