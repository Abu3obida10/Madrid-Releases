"""A row that leaves `failed` because it was read successfully is declared in the commit, by name.

Owner 2026-12-19 (parent 22:32 EET): run 3930 was refused by `guard_content_not_lost` on `data/row_page_reads.json` -
three rows in `failed` were gone and no `removed:` line declared them. Each of the three carried BOTH facts in its base
copy: `error: HTTP Error 500` from 03:48Z and `state: read_ok` with `read_ok_at_utc: 2026-12-18T19:14:19Z`. The build
dropping them is correct; the push was refused because the commit did not say so, which is the guard's contract.

The declaration is computed from the two documents, not written by hand, so the next such row is covered without
anyone remembering this run.
"""
import importlib.util
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
MODULE = os.path.join(HERE, '..', 'scripts', 'declare_the_rows_that_left_read_ok.py')


def load():
    spec = importlib.util.spec_from_file_location('declare_under_test', MODULE)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class TheRowThatLeftBecauseItWasRead(unittest.TestCase):
    def setUp(self):
        self.m = load()
        self.base = {'failed': [
            {'match_key': '2026-12-18|19:30|ys:9823|ys:8697', 'error': 'HTTP Error 500',
             'read_at_utc': '2026-12-18T03:48:39Z', 'state': 'read_ok',
             'read_ok_at_utc': '2026-12-18T19:14:19Z'},
            {'match_key': '2026-12-19|21:00|ys:1|ys:2', 'error': 'HTTP Error 500',
             'read_at_utc': '2026-12-19T20:00:00Z'},
        ]}

    def test_the_row_that_says_read_ok_is_declared(self):
        out = self.m.lines(self.base, {'failed': []})
        self.assertEqual(out, ['removed: data/row_page_reads.json 2026-12-18|19:30|ys:9823|ys:8697'])

    def test_a_row_that_is_still_failed_is_not_declared(self):
        out = self.m.lines(self.base, {'failed': self.base['failed']})
        self.assertEqual(out, [], 'nothing left, so nothing is owed')

    def test_a_row_that_left_without_the_proof_is_not_declared(self):
        out = self.m.lines(self.base, {'failed': [self.base['failed'][0]]})
        self.assertEqual(out, [], 'the row that carries no read_ok stays a loss the guard must refuse')


if __name__ == '__main__':
    unittest.main()
