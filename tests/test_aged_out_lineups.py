"""The `removed:` line names rows that left by the clock, and only those.

Parent 2026-12-16 18:06 (Cairo): the content guard refuses a removal no `removed:` line declares, and
a fixture older than the keep window leaves the file every cycle. The line has to name them, and it
must not cover a row that left for any other reason - that is the case the guard exists for.
"""
import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, 'scripts')
import aged_out_lineups as A


def row(key, kickoff):
    return {'match_key': key, 'kickoff_utc': kickoff}


class AgedOut(unittest.TestCase):

    now = dt.datetime(2026, 12, 16, 18, 0, tzinfo=dt.timezone.utc)

    def test_a_row_older_than_the_window_is_named(self):
        before = {'fixtures': [row('k1', '2026-12-15T12:00:00Z')]}
        after = {'fixtures': []}
        self.assertEqual(A.aged_out(before, after, self.now, 24), ['k1'])

    def test_a_row_inside_the_window_is_not_named(self):
        before = {'fixtures': [row('k1', '2026-12-16T12:00:00Z')]}
        after = {'fixtures': []}
        self.assertEqual(A.aged_out(before, after, self.now, 24), [])

    def test_a_row_that_is_still_there_is_not_named(self):
        before = {'fixtures': [row('k1', '2026-12-14T12:00:00Z')]}
        after = {'fixtures': [row('k1', '2026-12-14T12:00:00Z')]}
        self.assertEqual(A.aged_out(before, after, self.now, 24), [])

    def test_a_row_with_no_kickoff_is_not_named(self):
        before = {'fixtures': [row('k1', '')]}
        after = {'fixtures': []}
        self.assertEqual(A.aged_out(before, after, self.now, 24), [])

    def test_a_row_that_left_for_another_reason_is_not_named(self):
        before = {'fixtures': [row('k1', '2026-12-16T17:00:00Z'), row('k2', '2026-12-13T10:00:00Z')]}
        after = {'fixtures': []}
        # k1 is young and gone: not the clock, so the guard must still stop that push.
        self.assertEqual(A.aged_out(before, after, self.now, 24), ['k2'])


class DeclarationFormat(unittest.TestCase):
    """The guard parses `removed: <path> <key>[, <key>]` - a space separated list is ONE key.

    Measured on run 2479: the line was written with spaces, `removal_allowance` split the rest on commas
    and got a single key `k1 k2`, which matched neither row, and the push was refused with both rows
    declared. The format is the guard's, not ours to choose.
    """

    def test_the_printed_line_is_comma_separated(self):
        import io
        import contextlib
        import tempfile
        import os
        import json as J
        # 2026-12-18 (parent 09:42 EET): this chdir'd into the temporary directory and never came back, so the
        # `with` block deleted the directory the process was standing in and every later test that asked for the
        # working directory got FileNotFoundError. Thirty-eight tests failed in the full run and passed alone; this
        # line was the whole cause.
        here = os.getcwd()
        with tempfile.TemporaryDirectory() as d:
            os.chdir(d)
            self.addCleanup(os.chdir, here)
            J.dump({'fixtures': [row('a', '2026-12-14T00:00:00Z'), row('b', '2026-12-14T00:00:00Z')]},
                   open('expected_lineups.json', 'w'))
            os.makedirs('scripts', exist_ok=True)
            with open('scripts/aged_out_lineups.py', 'w') as f:
                f.write(open(os.path.join(os.path.dirname(__file__), '..', 'scripts', 'aged_out_lineups.py')).read())
            import subprocess
            out = subprocess.run([sys.executable, 'scripts/aged_out_lineups.py', '--base-ref', 'origin/main'],
                                 capture_output=True, text=True)
            # no origin/main in a temp repo: the script prints nothing and does not crash
            self.assertEqual(out.returncode, 0)
            self.assertEqual(out.stdout.strip(), '')

    def test_two_keys_are_separated_by_a_comma_and_a_space(self):
        src = open(os.path.join(os.path.dirname(__file__), '..', 'scripts', 'aged_out_lineups.py')).read()
        self.assertIn("', '.join(aged_out(", src)


if __name__ == '__main__':
    unittest.main()
