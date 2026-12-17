#!/usr/bin/env python3
"""A fixture read against the clock may not be pinned to a date that has passed.

This file has to spell both halves of the rule - an old date and a window argument - to prove the guard fires, so the
guard names it and skips it. That is the one file it does not read, and the reason is written in it.

Owner 2026-12-17 (parent 16:41 EET), after `test_the_builder_loop_records_a_score_conflict` spent five days failing
on a fixture whose kickoff had fallen out of a 48 hour window. The guard is `scripts/fixture_dates_are_relative.py`;
these tests keep it honest in both directions - it refuses a new old date in a file that reads the clock, and it
leaves alone the 420 files whose date is just a value in a document.
"""
import io
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPT = os.path.join(ROOT, 'scripts', 'fixture_dates_are_relative.py')


def run(tests_dir, baseline):
    return subprocess.run([sys.executable, SCRIPT, '--tests-dir', tests_dir, '--baseline', baseline],
                          capture_output=True, text=True)


class TheGuard(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(__import__('shutil').rmtree, self.dir, ignore_errors=True)
        self.tests = os.path.join(self.dir, 'tests')
        os.makedirs(self.tests)
        self.baseline = os.path.join(self.dir, 'none.baseline')

    def write(self, name, body):
        with io.open(os.path.join(self.tests, name), 'w', encoding='utf-8') as fh:
            fh.write(body)

    def test_an_old_date_in_a_file_that_reads_the_clock_is_refused(self):
        self.write('test_x.py', "ROW = {'match_key': '2026-11-01|17:00|ys:1|ys:2'}\n"
                                "main(['--hours-back', '48'])\n")
        r = run(self.tests, self.baseline)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn('test_x.py', r.stdout)
        self.assertIn('NEW', r.stdout)

    def test_an_old_date_in_a_file_that_reads_no_clock_is_left_alone(self):
        self.write('test_y.py', "ROW = {'match_key': '2026-11-01|17:00|ys:1|ys:2'}\n"
                                "self.assertEqual(build(ROW), ROW)\n")
        r = run(self.tests, self.baseline)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('0 new', r.stdout)

    def test_a_relative_fixture_passes(self):
        self.write('test_z.py', "import datetime as dt\n"
                                "KICK = dt.datetime.utcnow() - dt.timedelta(hours=3)\n"
                                "ROW = {'match_key': KICK.strftime('%Y-%m-%d|%H:%M') + '|ys:1|ys:2'}\n"
                                "main(['--hours-back', '48'])\n")
        r = run(self.tests, self.baseline)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_a_baselined_file_is_counted_and_not_refused(self):
        self.write('test_w.py', "ROW = {'match_key': '2026-11-01|17:00|ys:1|ys:2'}\n"
                                "main(['--hours-back', '48'])\n")
        with io.open(self.baseline, 'w', encoding='utf-8') as fh:
            fh.write('test_w.py 1 2026-11-01\n')
        r = run(self.tests, self.baseline)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('baselined', r.stdout)

    def test_the_shipped_tree_has_no_new_one(self):
        r = subprocess.run([sys.executable, SCRIPT], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('0 new', r.stdout)


if __name__ == '__main__':
    unittest.main(verbosity=2)
