"""A numeric field carries a number or null, and an absent score is null and not the word 'none'.

Owner 2026-12-08 (parent): 33 rows in live_ticks.json carried Arabic text in `minute` («انتهت المباراة») where the
app reads a number, and 8 rows in match_center.json carried `score_source_state: "none"` where the absence itself
is the value. Both are the same defect in different fields: a word where the field's own type is the answer.
"""
import datetime as dt
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'scripts'))

import build_match_center as C  # noqa: E402
import live_job as L  # noqa: E402

NOW = dt.datetime(2026, 12, 8, 13, 40, tzinfo=dt.timezone.utc)


class NumericMinute(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self._tmp, ignore_errors=True)
        self._orig = L.TICKS
        L.TICKS = os.path.join(self._tmp, 'live_ticks.json')

    def tearDown(self):
        L.TICKS = self._orig

    def test_an_arabic_state_in_minute_leaves_the_number_null_and_the_text_beside_it(self):
        L.write_ticks([{'match_key': '2026-12-02|10:00|ys:46038|ys:6582', 'status': 'finished',
                        'minute': 'انتهت المباراة', 'score_home': 1, 'score_away': 0}], NOW)
        tick = json.load(open(L.TICKS))['matches']['2026-12-02|10:00|ys:46038|ys:6582']
        self.assertIsNone(tick['minute'])
        self.assertEqual(tick['minute_text'], 'انتهت المباراة')
        self.assertEqual(tick['status'], 'FT')

    def test_a_printed_minute_keeps_its_number(self):
        L.write_ticks([{'match_key': '2026-12-02|10:00|ys:46038|ys:6582', 'status': 'live',
                        'minute': "67'", 'score_home': 1, 'score_away': 0}], NOW)
        tick = json.load(open(L.TICKS))['matches']['2026-12-02|10:00|ys:46038|ys:6582']
        self.assertEqual(tick['minute'], 67)
        self.assertEqual(tick['minute_text'], "67'")


class AbsentScoreIsNull(unittest.TestCase):
    def test_a_row_with_no_score_says_nothing_in_score_source_state(self):
        rows = [{'match_key': 'k', 'score_home': None, 'score_away': None}]
        counts = C.annotate_score_source_state(rows)
        self.assertIsNone(rows[0]['score_source_state'])
        self.assertEqual(counts['none'], 1)

    def test_a_row_with_a_score_and_a_page_is_sourced(self):
        rows = [{'match_key': 'k', 'score_home': 1, 'score_away': 0, 'source_url': 'https://example.test/m'}]
        C.annotate_score_source_state(rows)
        self.assertEqual(rows[0]['score_source_state'], 'sourced')


if __name__ == '__main__':
    unittest.main()
