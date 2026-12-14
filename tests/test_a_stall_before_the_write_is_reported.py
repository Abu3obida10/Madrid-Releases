"""A lane that stopped is reported by the first run that comes back, not by a cron that was not looking.

2026-12-10: match_details/index.json was written 54 times in 24 hours, median gap 26.8 minutes, and the largest gap
was 81.1 minutes (2026-12-09T19:15:57Z -> 20:37:04Z) while the repo took 410 commits from other lanes in the same
two hours. Nothing said so: the file was young again by the time anything looked at it. These tests pin the two
directions - a file that was past the limit before the write screams, and a file that was inside it stays quiet -
because a guard that screams at everything is worth the same as a guard that screams at nothing.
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
import check_layer_freshness as F  # noqa: E402

KEY = 'match_details/index.json'
LIMITS = os.path.join(ROOT, 'scripts', 'feed_gate', 'limits.json')
NOW = dt.datetime(2026, 12, 10, 10, 0, 0, tzinfo=dt.timezone.utc)


class TheStall(unittest.TestCase):
    def line(self, minutes_old, limits=LIMITS):
        stamp = (NOW - dt.timedelta(minutes=minutes_old)).strftime('%Y-%m-%dT%H:%M:%SZ')
        return F.stalled_before_write(KEY, stamp, NOW, limits)

    def test_a_file_that_was_95_minutes_old_before_the_write_screams(self):
        line = self.line(95)
        self.assertEqual(
            line,
            'freshness: match_details/index.json was 95.0 min old before this write (limit 90) - '
            'the pipeline stalled, the file did not go stale by itself')

    def test_a_file_that_was_85_minutes_old_stays_quiet(self):
        self.assertIsNone(self.line(85))

    def test_the_measured_stall_of_the_ninth_stays_quiet_at_ninety(self):
        # 81.1 minutes, 2026-12-09T19:15:57Z -> 20:37:04Z: the gap the limit was chosen to sit above
        self.assertIsNone(self.line(81.1))

    def test_a_first_build_is_not_a_stall(self):
        self.assertIsNone(F.stalled_before_write(KEY, '', NOW, LIMITS))
        self.assertIsNone(F.stalled_before_write(KEY, None, NOW, LIMITS))

    def test_the_number_comes_from_limits_json_and_not_from_this_file(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        path = os.path.join(d, 'limits.json')
        with open(path, 'w', encoding='utf-8') as f:
            json.dump({'source_read_stale_after_hours': {KEY: 1}}, f)
        self.assertEqual(self.line(65, path),
                         'freshness: match_details/index.json was 65.0 min old before this write (limit 60) - '
                         'the pipeline stalled, the file did not go stale by itself')
        self.assertIsNone(self.line(55, path))

    def test_the_published_limit_is_ninety_minutes(self):
        with open(LIMITS, encoding='utf-8') as f:
            table = (json.load(f) or {}).get('source_read_stale_after_hours') or {}
        self.assertEqual(float(table[KEY]) * 60, 90.0)

    def test_the_builder_calls_it_after_the_write(self):
        with open(os.path.join(ROOT, 'scripts', 'build_match_details_feed.py'), encoding='utf-8') as f:
            src = f.read()
        self.assertIn('freshness.stalled_before_write(INDEX, _prev_read)', src)
        # and it reads the clock the file carried before the write, not the one it just wrote
        self.assertIn("_prev_read = str((_prev_idx or {}).get('source_read_at') or '')", src)
        self.assertLess(src.index("_prev_read = str("), src.index('freshness.stalled_before_write(INDEX, _prev_read)'))


if __name__ == '__main__':
    unittest.main()
