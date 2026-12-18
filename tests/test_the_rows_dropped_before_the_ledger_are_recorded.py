#!/usr/bin/env python3
"""The rows that left before the ledger existed are written into it, from the commits, with a reason that says so.

Owner 2026-12-18 (parent 10:41 EET). Nine rows left `match_live.json` at 08:29Z (476 -> 467) and the ledger landed
after them. A hand-written entry inside a file a lane rebuilds disappears in the first cycle, so the record is a
script that reads the difference from git - and it says `dropped_before_the_ledger_existed`, because a reader in a
week must be able to tell a row recorded at the time from one recorded afterwards.
"""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import record_the_rows_dropped_before_the_ledger_existed as R  # noqa: E402

AT = '2026-12-18T08:29:22Z'


def _doc(keys):
    return {'rows': [{'match_key': k, 'status': 'scheduled', 'kickoff_utc': '2026-12-17T20:00:00Z'} for k in keys]}


class TheRowsAreRecorded(unittest.TestCase):
    def test_the_difference_between_two_commits_is_the_list(self):
        before = _doc(['a', 'b', 'c'])
        after = _doc(['a'])
        got = R.rows_that_left(before, after, AT)
        self.assertEqual([e['match_key'] for e in got], ['b', 'c'])
        self.assertTrue(all(e['why'] == R.WHY for e in got))
        self.assertTrue(all(e['dropped_at'] == AT for e in got))

    def test_writing_twice_does_not_duplicate(self):
        tmp = tempfile.mkdtemp()
        live = os.path.join(tmp, 'match_live.json')
        with open(live, 'w', encoding='utf-8') as fh:
            json.dump({'rows': [], 'rows_dropped_never_started_keys': []}, fh)
        argv = ['--before', 'f9cf14f2', '--after', 'bd0fa903', '--at', AT, '--live', live, '--write']
        self.assertEqual(R.main(argv), 0)
        with open(live, encoding='utf-8') as fh:
            first = json.load(fh)
        self.assertEqual(first['rows_dropped_never_started'], 9)
        self.assertEqual(R.main(argv), 0)
        with open(live, encoding='utf-8') as fh:
            second = json.load(fh)
        self.assertEqual(len(second['rows_dropped_never_started_keys']), 9)

    def test_the_reason_is_not_the_ordinary_one(self):
        self.assertNotEqual(R.WHY, 'its kickoff passed more than 210 minute(s) ago and the row still says it has not started')


if __name__ == '__main__':
    unittest.main()
