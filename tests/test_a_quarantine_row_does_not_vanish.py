#!/usr/bin/env python3
"""A row in `data/quarantine.json` does not vanish while its fixture is inside the window.

Owner 2026-12-18 (parent 18:54 EET). Run 50338551235 built a `cleared` of 1 row, and the file that reached the push
carried 0 - the content guard refused it:

    content guard: REFUSED - 2 removal(s) that no `removed:` line declares
      data/quarantine.json (rows:cleared): {'base_rows': 2, 'local_rows': 0, 'missing_rows': 2}
        undeclared match_key=2026-12-18|13:00|ys:550433|ys:1787233
        undeclared match_key=2026-12-20|19:00|ys:101628|ys:102106

The centre was already 57 minutes old with six fixtures in play. Whatever emptied the list, the rule the file states
is the one that has to hold at the end: a row leaves only when its own fixture is past the guard's window. A row that
was published and is missing comes back as `released`, with the reason written on it.
"""
import datetime as dt
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import quarantine_centre_rows as Q  # noqa: E402

NOW = dt.datetime(2026, 12, 18, 16, 54, 0, tzinfo=dt.timezone.utc)
FUTURE = '2026-12-20|19:00|ys:101628|ys:102106'
PAST = '2026-12-18|13:00|ys:550433|ys:1787233'


class ARowDoesNotVanish(unittest.TestCase):
    def _old(self):
        return {FUTURE: {'match_key': FUTURE, 'field': 'channel_ar', 'value': 'ثمانية'},
                PAST: {'match_key': PAST, 'field': 'channel_ar', 'value': 'ثمانية'}}

    def test_a_future_row_that_the_build_dropped_comes_back_released(self):
        out, pruned, counts = Q._keep_the_rows_that_left([], self._old(), {}, NOW, 210)
        keys = {c['match_key']: c for c in out}
        self.assertIn(FUTURE, keys, 'a fixture two days away lost its row')
        self.assertEqual(keys[FUTURE]['state'], 'released')
        self.assertTrue(keys[FUTURE].get('released_because') or keys[FUTURE].get('restored_because'),
                        'the row came back without saying why')

    def test_a_row_past_the_window_may_still_leave(self):
        out, pruned, counts = Q._keep_the_rows_that_left([], {PAST: self._old()[PAST]}, {}, NOW, 210)
        self.assertEqual(out, [], 'a row past the window was kept - the prune would never empty the file')
        self.assertEqual([p['match_key'] for p in pruned], [PAST])

    def test_a_row_that_is_still_cleared_is_not_duplicated(self):
        this_run = [{'match_key': FUTURE, 'field': 'channel_ar', 'value': 'ثمانية'}]
        out, pruned, counts = Q._keep_the_rows_that_left(this_run, self._old(), {}, NOW, 210)
        self.assertEqual([c['match_key'] for c in out].count(FUTURE), 1)


if __name__ == '__main__':
    unittest.main()
