"""The `removed:` line names rows that left by the clock, and only those.

Parent 2026-12-16 18:06 (Cairo): the content guard refuses a removal no `removed:` line declares, and
a fixture older than the keep window leaves the file every cycle. The line has to name them, and it
must not cover a row that left for any other reason - that is the case the guard exists for.
"""
import datetime as dt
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


if __name__ == '__main__':
    unittest.main()
