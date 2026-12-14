"""A tick row reports the age of the read behind its score, not the age of the file.

generated_utc and age_s move whenever live_ticks.json is rebuilt, so on the served file every row carried the same
age and every row passed a gate meant to catch a score that had stopped being read. These tests pin the per-row
clock: an integer number of seconds from the row's own read instant, and None when the row has no read behind it.
None and not 0, because 0 says "read just now" and a row that was never read has nothing to report.
"""
import datetime as dt
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import live_job as L

NOW = dt.datetime(2026, 12, 10, 12, 0, 0, tzinfo=dt.timezone.utc)


def tick_row(key, read_at):
    return {'match_key': key, 'status': 'live', 'minute': 63, 'score_home': 1, 'score_away': 0,
            'read_at_utc': read_at}


class ScoreReadAge(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)
        self._ticks = L.TICKS
        L.TICKS = os.path.join(self.d, 'live_ticks.json')

    def tearDown(self):
        L.TICKS = self._ticks

    def published(self):
        with open(L.TICKS, encoding='utf-8') as f:
            return json.load(f)['matches']

    def test_a_row_read_seven_minutes_ago_reports_four_hundred_and_twenty(self):
        L.write_ticks([tick_row('2026-12-10|14:00|ys:1|ys:2', '2026-12-10T11:53:00Z')], NOW)
        row = self.published()['2026-12-10|14:00|ys:1|ys:2']
        self.assertEqual(row['score_read_age_s'], 420)
        self.assertEqual(row['score_read_at_utc'], '2026-12-10T11:53:00Z')

    def test_a_row_with_no_read_behind_it_reports_none_and_not_zero(self):
        L.write_ticks([tick_row('2026-12-10|14:00|ys:3|ys:4', None)], NOW)
        row = self.published()['2026-12-10|14:00|ys:3|ys:4']
        self.assertIsNone(row['score_read_age_s'])
        self.assertNotIn('score_read_at_utc', row)

    def test_the_age_is_measured_from_the_row_not_from_the_file(self):
        """Two rows read at different times carry different ages in one publish."""
        L.write_ticks([tick_row('2026-12-10|14:00|ys:5|ys:6', '2026-12-10T11:00:00Z'),
                       tick_row('2026-12-10|16:00|ys:7|ys:8', '2026-12-10T11:59:30Z')], NOW)
        rows = self.published()
        self.assertEqual(rows['2026-12-10|14:00|ys:5|ys:6']['score_read_age_s'], 3600)
        self.assertEqual(rows['2026-12-10|16:00|ys:7|ys:8']['score_read_age_s'], 30)

    def test_a_carried_row_ages_on_every_publish_without_being_re_read(self):
        """A row this run did not touch keeps its own clock, so its age grows instead of freezing at the file's."""
        L.write_ticks([tick_row('2026-12-10|14:00|ys:9|ys:10', '2026-12-10T11:00:00Z')], NOW)
        later = NOW + dt.timedelta(minutes=10)
        L.write_ticks([], later)
        self.assertEqual(self.published()['2026-12-10|14:00|ys:9|ys:10']['score_read_age_s'], 4200)

    def test_the_age_is_never_negative(self):
        L.write_ticks([tick_row('2026-12-10|14:00|ys:11|ys:12', '2026-12-10T12:00:05Z')], NOW)
        self.assertEqual(self.published()['2026-12-10|14:00|ys:11|ys:12']['score_read_age_s'], 0)


if __name__ == '__main__':
    unittest.main()
