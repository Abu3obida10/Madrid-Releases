"""health.json carries the centre's quarantine record as it is, and says so when the record is missing.

Owner 2026-12-09 (parent 10:22): the quarantine owns the numbers (data/quarantine.json); the gate reads the file and
adds no logic. A missing or broken file is `unreadable`, never an empty record that reads as zero rows held.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts', 'feed_gate'))
import validate_feeds as V  # noqa: E402


class CentreQuarantineBlock(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)
        os.makedirs(os.path.join(self.d, 'data'))

    def tearDown(self):
        shutil.rmtree(self.d)

    def test_the_file_is_carried_as_it_is(self):
        doc = {'schema': 1, 'held_back': 1, 'rows': [{'match_key': 'a|1'}], 'over_budget': False}
        json.dump(doc, open(os.path.join(self.d, 'data', 'quarantine.json'), 'w'))
        self.assertEqual(V.centre_quarantine_block(self.d), doc)

    def test_a_missing_file_is_unreadable_not_zero(self):
        self.assertEqual(V.centre_quarantine_block(self.d), {'status': 'unreadable'})

    def test_a_broken_file_is_unreadable(self):
        open(os.path.join(self.d, 'data', 'quarantine.json'), 'w').write('{')
        self.assertEqual(V.centre_quarantine_block(self.d), {'status': 'unreadable'})

    def test_the_real_tree_is_the_clean_record(self):
        b = V.centre_quarantine_block(ROOT)
        self.assertEqual((b.get('held_back'), b.get('over_budget')), (0, False))


if __name__ == '__main__':
    unittest.main()
