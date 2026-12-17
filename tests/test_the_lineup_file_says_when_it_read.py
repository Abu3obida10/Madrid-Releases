"""expected_lineups.json publishes when it last read its source.

Owner 2026-12-17 (parent 10:27 Cairo): the file is built from pages it reads and carried no read stamp at the root, so
`scripts/guard_read_at.py` answered "no read" for it and no freshness guard could watch it. The stamp is the newest
`checked_at` across the fixtures - the newest moment a row's page was read - and nothing is written when no row
carries one.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, 'scripts'))

import build_expected_lineups as B  # noqa: E402


class TheLineupFileSaysWhenItRead(unittest.TestCase):
    def test_the_newest_check_is_the_stamp(self):
        doc = {'fixtures': [{'checked_at': '2026-12-17T04:00:00Z'}, {'checked_at': '2026-12-17T05:00:00Z'}]}
        self.assertEqual(B.newest_check(doc), '2026-12-17T05:00:00Z')

    def test_a_document_with_no_check_writes_nothing(self):
        self.assertIsNone(B.newest_check({'fixtures': [{'match_key': 'k'}]}))
        self.assertIsNone(B.newest_check({}))

    def test_a_row_that_is_not_an_object_is_skipped(self):
        doc = {'fixtures': [None, 'x', {'checked_at': '2026-12-17T01:00:00Z'}]}
        self.assertEqual(B.newest_check(doc), '2026-12-17T01:00:00Z')


if __name__ == '__main__':
    unittest.main()
