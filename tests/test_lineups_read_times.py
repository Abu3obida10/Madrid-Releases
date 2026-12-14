"""Every entry in the lineups index states when it was read, taken from its own fixture file.

Owner 2026-12-07 (parent): 407 entries written by the merge carried no checked_at, so the served index could not say
when a lineup was read. The read time is not missing - each fixture file under lineups/ records read_at_utc - it just
was not carried into the index entry. An entry with no read time anywhere keeps none: the count of entries without one
is a finding, not something to fill with the build clock.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import merge_lineups_export as X


class ReadTimes(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        os.makedirs(os.path.join(self.dir, 'lineups'), exist_ok=True)
        self._rel = 'lineups/2026_12_07_12_15_ys_1_ys_2.json'
        with open(os.path.join(self.dir, self._rel), 'w', encoding='utf-8') as f:
            json.dump({'match_key': 'k1', 'read_at_utc': '2026-12-07T07:53:25Z'}, f)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def _index(self, entries):
        return {'matches': entries}

    def test_an_entry_without_a_read_time_takes_its_files(self):
        idx = self._index({'k1': {'file': self._rel}})
        got = X.backfill_read_times(idx, os.path.join(self.dir, 'lineups'))
        self.assertEqual(got, 1)
        self.assertEqual(idx['matches']['k1']['checked_at'], '2026-12-07T07:53:25Z')

    def test_an_entry_that_states_its_own_read_time_is_not_rewritten(self):
        idx = self._index({'k1': {'file': self._rel, 'checked_at': '2026-12-07T09:00:00Z'}})
        self.assertEqual(X.backfill_read_times(idx, os.path.join(self.dir, 'lineups')), 0)
        self.assertEqual(idx['matches']['k1']['checked_at'], '2026-12-07T09:00:00Z')

    def test_an_entry_whose_file_is_gone_stays_without_one(self):
        idx = self._index({'k1': {'file': 'lineups/nope.json'}})
        self.assertEqual(X.backfill_read_times(idx, os.path.join(self.dir, 'lineups')), 0)
        self.assertNotIn('checked_at', idx['matches']['k1'])

    def test_the_documents_own_aggregates_follow_the_entries(self):
        idx = self._index({'k1': {'file': self._rel}, 'k2': {'file': 'lineups/nope.json'}})
        X.backfill_read_times(idx, os.path.join(self.dir, 'lineups'))
        X.restamp(idx)
        self.assertEqual(idx['entries_with_checked_at'], 1)
        self.assertEqual(idx['entries_without_checked_at'], 1)
        self.assertEqual(idx['oldest_checked_at'], '2026-12-07T07:53:25Z')


if __name__ == '__main__':
    unittest.main()
