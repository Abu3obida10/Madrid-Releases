#!/usr/bin/env python3
"""A row that was skipped and is no longer skipped stays in `score_backfill.json`, with what happened to it.

Owner 2026-12-18 (parent 11:13 EET). `skipped_rows` was this run's list and nothing else, so a row skipped yesterday
and filled today disappeared - and the content guard refused the centre's push:

    content guard: REFUSED - 1 removal(s) that no `removed:` line declares
      data/score_backfill.json (rows:skipped_rows): missing_rows 1, undeclared match_key=2026-12-18|17:30|ys:205686|ys:205687

That fixture has not kicked off yet, so the window could not prove it was over: the row had not been lost, it had
stopped being a question, and the file had no way to say so. Two hours of the centre went with it.
"""
import datetime as dt
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import backfill_scores as B  # noqa: E402

NOW = dt.datetime(2026, 12, 18, 11, 14, 0)
KEY = '2026-12-18|17:30|ys:205686|ys:205687'


def _previous(rows):
    tmp = tempfile.mkdtemp()
    path = os.path.join(tmp, 'score_backfill.json')
    with open(path, 'w', encoding='utf-8') as fh:
        json.dump({'skipped_rows': rows}, fh, ensure_ascii=False)
    return path


class ASkippedRowThatWasFilledStays(unittest.TestCase):
    def test_a_filled_row_is_carried_with_its_score(self):
        path = _previous([{'match_key': KEY, 'reason': 'kickoff is in the future',
                           'kickoff_utc': '2026-12-18T17:30:00Z'}])
        got = B.carry_the_skipped_rows_that_stopped_being_skipped(
            path, [], {KEY: {'score': {'home': 2, 'away': 1}}}, NOW)
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0]['state'], 'filled')
        self.assertEqual(got[0]['score'], {'home': 2, 'away': 1})
        self.assertEqual(got[0]['filled_at'], '2026-12-18T11:14:00Z')

    def test_a_row_that_is_still_skipped_is_not_duplicated(self):
        path = _previous([{'match_key': KEY, 'kickoff_utc': '2026-12-18T17:30:00Z'}])
        got = B.carry_the_skipped_rows_that_stopped_being_skipped(
            path, [{'match_key': KEY, 'reason': 'kickoff is in the future'}], {}, NOW)
        self.assertEqual([r['match_key'] for r in got], [KEY])
        self.assertNotIn('state', got[0])

    def test_a_row_whose_fixture_is_two_days_over_is_not_carried(self):
        path = _previous([{'match_key': '2026-12-10|18:00|ys:1|ys:2', 'kickoff_utc': '2026-12-10T18:00:00Z'}])
        self.assertEqual(B.carry_the_skipped_rows_that_stopped_being_skipped(path, [], {}, NOW), [])

    def test_no_previous_file_is_no_change(self):
        self.assertEqual(B.carry_the_skipped_rows_that_stopped_being_skipped(
            os.path.join(tempfile.mkdtemp(), 'nope.json'), [], {}, NOW), [])


if __name__ == '__main__':
    unittest.main()
