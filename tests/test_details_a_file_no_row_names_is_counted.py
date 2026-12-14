"""A match file no index row points at is counted, not left as a silence.

The index is what a consumer enumerates the population from; the file is what it fetches. On the served tree at
2026-12-11 there were 391 match files that no index row named, and `not_indexed` said 0 - a counter that read clean
because it counted the centre against the rows and never looked at the disk.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import build_match_details_feed as b  # noqa: E402


class AFileNoRowNamesIsCounted(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        for name in ('a.json', 'b.json', 'c.json', 'index.json'):
            with open(os.path.join(self.dir, name), 'w', encoding='utf-8') as f:
                json.dump({'match_key': name}, f)

    def test_a_file_no_row_points_at_is_named(self):
        rows = {'k1': {'file': 'match_details/a.json'}, 'k2': {'file': 'match_details/b.json'}}
        self.assertEqual(b.files_the_index_does_not_name(self.dir, rows), ['c.json'])

    def test_a_file_a_row_points_at_is_not_named(self):
        rows = {'k1': {'file': 'match_details/a.json'}, 'k2': {'file': 'match_details/b.json'},
                'k3': {'file': 'match_details/c.json'}}
        self.assertEqual(b.files_the_index_does_not_name(self.dir, rows), [])

    def test_the_index_file_itself_is_not_a_match_file(self):
        self.assertNotIn('index.json', b.files_the_index_does_not_name(self.dir, {}))


if __name__ == '__main__':
    unittest.main()


class TheTwoKindsOfUnnamedFileAreNamedApart(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        docs = {
            'old_key.json': {'match_key': '2026-11-29|03:45|h967e627d|hb0d35517',
                             'kickoff_utc': '2026-11-29T03:45:00Z', 'home_ar': 'بورتلاند', 'away_ar': 'دالاس'},
            'gone.json': {'match_key': '2026-11-29|11:15|hx|hy',
                          'kickoff_utc': '2026-11-29T11:15:00Z', 'home_ar': 'أدو دن هاخ', 'away_ar': 'أوتريخت'},
        }
        for name, doc in docs.items():
            with open(os.path.join(self.dir, name), 'w', encoding='utf-8') as f:
                json.dump(doc, f, ensure_ascii=False)

    def test_a_file_for_a_fixture_the_index_carries_another_way_is_not_a_missing_match(self):
        rows = {'2026-11-29|03:45|ys:307690|ys:6399': {'file': 'match_details/x.json',
                                                       'kickoff_utc': '2026-11-29T03:45:00Z',
                                                       'home_ar': 'بورتلاند', 'away_ar': 'دالاس'}}
        out = b.classify_unnamed_files(self.dir, ['old_key.json', 'gone.json'], rows)
        self.assertEqual(out['same_match_other_key'], ['old_key.json'])
        self.assertEqual(out['match_not_in_centre'], ['gone.json'])
