"""The counts block describes the file, not the run that wrote it.

A consumer sizes the feed from counts. When counts carried the run's numbers, the file served 1,546
rows over 212 fixtures while counts said rows: 2 - a trap that looks like data. These assertions fail
on that shape: counts.rows must equal the rows the file actually serves, counts.fixtures must equal
the fixtures it holds, and the run's own counters must be one level down, under counts.run.
"""
import json
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class CountsDescribeTheFile(unittest.TestCase):
    def setUp(self):
        with open(os.path.join(ROOT, 'match_h2h.json'), encoding='utf-8') as f:
            self.doc = json.load(f)

    def test_counts_rows_equal_the_rows_the_file_serves(self):
        rows = sum(len(v.get('matches') or []) for v in self.doc['fixtures'])
        self.assertGreater(rows, 0)
        self.assertEqual(self.doc['counts']['rows'], rows)

    def test_counts_fixtures_equal_the_fixtures_the_file_holds(self):
        self.assertEqual(self.doc['counts']['fixtures'], len(self.doc['fixtures']))

    def test_run_counters_live_under_run_not_at_the_top(self):
        counts = self.doc['counts']
        self.assertIn('fixtures_read', counts['run'])
        self.assertNotIn('fixtures_read', [k for k in counts if k != 'run'])

    def test_an_entry_may_lack_matches_total_and_the_note_says_so(self):
        missing = [v for v in self.doc['fixtures'] if 'matches_total' not in v]
        self.assertEqual(counts_missing := self.doc['counts']['entries_without_matches_total'],
                         len(missing))
        if missing:
            self.assertIn('may lack matches_total', self.doc['note'])
            for v in missing:
                self.assertFalse(v.get('matches'))


if __name__ == '__main__':
    unittest.main()
