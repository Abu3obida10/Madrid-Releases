"""A lineup file that states nobody is not a lineup, and the row says so instead of saying nothing.

Owner 2026-12-13 (parent): 275 finished matches carried no lineup and no reason. Every one of their lineup files
exists with zero rows on both sides - the source has no XI for the fixture - so the index said `has.lineups: true`
about a block the document does not have, and the reader was told nothing at all.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import build_match_details_feed as f  # noqa: E402


class ALineupFileWithNoStartersSaysSo(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)

    def write(self, name, doc):
        with open(os.path.join(self.dir, name + '.json'), 'w', encoding='utf-8') as fh:
            json.dump(doc, fh)

    def test_a_file_with_rows_is_a_lineup_and_an_empty_one_is_not(self):
        self.write('a', {'match_key': 'k1', 'home': {'rows': [{'name_ar': 'لاعب'}]}, 'away': {'rows': []}})
        self.write('b', {'match_key': 'k2', 'home': {'rows': []}, 'away': {'rows': []}})
        keys, with_rows, files = f.lineup_keys(self.dir)
        self.assertEqual(files, 2)
        self.assertEqual(keys, {'k1', 'k2'})
        self.assertEqual(with_rows, {'k1'})

    def test_a_file_that_does_not_parse_is_not_a_key(self):
        with open(os.path.join(self.dir, 'bad.json'), 'w', encoding='utf-8') as fh:
            fh.write('{not json')
        keys, with_rows, files = f.lineup_keys(self.dir)
        self.assertEqual((keys, with_rows, files), (set(), set(), 1))


if __name__ == '__main__':
    unittest.main()
