"""The 14-day window is code, and a file that is not a day is not touched."""
import datetime as dt
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import prune_live_history as prune  # noqa: E402


class TheWindow(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()

    def touch(self, *names):
        for n in names:
            open(os.path.join(self.dir, n), 'w').close()

    def test_a_day_older_than_the_window_goes_and_a_day_inside_it_stays(self):
        self.touch('2026-12-01.jsonl', '2026-12-10.jsonl', '2026-12-17.jsonl')
        doomed, kept = prune.plan(self.dir, 14, dt.date(2026, 12, 18))
        self.assertEqual(['2026-12-01.jsonl'], [d[0] for d in doomed])
        self.assertEqual(['2026-12-10.jsonl', '2026-12-17.jsonl'], sorted(k[0] for k in kept))

    def test_the_day_being_written_is_not_counted_as_old(self):
        self.touch('2026-12-18.jsonl')
        doomed, kept = prune.plan(self.dir, 0, dt.date(2026, 12, 18))
        self.assertEqual([], [d[0] for d in doomed])
        self.assertEqual(['2026-12-18.jsonl'], [k[0] for k in kept])

    def test_a_file_that_is_not_a_day_is_left_alone(self):
        self.touch('README.md', 'restored-2026-12-01T00:00:00Z.json', '2026-12-01.jsonl')
        doomed, _ = prune.plan(self.dir, 14, dt.date(2026, 12, 18))
        self.assertEqual(['2026-12-01.jsonl'], [d[0] for d in doomed])

    def test_a_check_file_is_dated_from_its_own_name(self):
        self.touch('check-2026-12-01.json', 'check-2026-12-17.json')
        doomed, kept = prune.plan(self.dir, 14, dt.date(2026, 12, 18))
        self.assertEqual(['check-2026-12-01.json'], [d[0] for d in doomed])
        self.assertEqual(['check-2026-12-17.json'], [k[0] for k in kept])


if __name__ == '__main__':
    unittest.main()
