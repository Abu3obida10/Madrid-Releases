"""A shared clock that converts to the kickoff the file already holds is the kickoff, not the page's default.

2026-12-10 (parent): the rule that refuses a clock repeated down a page also refused 21 fixtures whose printed
clock converts exactly to the kickoff match_channels already carries - فولهام x برينتفورد printed 07:00 ص, the page
named America/Los_Angeles, and 07:00 there is 15:00Z, which is what the row says. The slots table is not the only
record of when a competition plays: for one pair, the row is direct evidence, and a clock it confirms needs no
table. A fixture with no row is untouched by this and is still judged by the slots alone.
"""
import datetime as dt
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(REPO, 'scripts'))

import ys_day_fixtures as Y  # noqa: E402

DAY = dt.date(2027, 1, 10)
SLOTS = {"الدوري الإسباني": [{"utc": {"13:00", "15:15", "17:30", "20:00"},
                             "lo": dt.datetime(2026, 10, 25, tzinfo=dt.timezone.utc),
                             "hi": dt.datetime(2027, 3, 28, tzinfo=dt.timezone.utc)}]}
COMPS = {"الدوري الإسباني": {}}
ROWS = [{"ids": [str(100 + i), str(200 + i)], "clock": ("08", "00", "ص"), "comp": "الدوري الإسباني",
         "home": "h%d" % i, "away": "a%d" % i, "round": "10", "match_id": str(100 + i),
         "status": "not_started"} for i in range(9)]


class ASharedClockTheRowConfirms(unittest.TestCase):

    def test_without_a_row_the_shared_clock_is_still_refused(self):
        got = Y.default_clock_strips(ROWS, DAY, "America/Chicago", slots=SLOTS, comps=COMPS)
        self.assertEqual(len(got), 9)

    def test_a_row_holding_that_minute_confirms_the_clock(self):
        got = Y.default_clock_strips(ROWS, DAY, "America/Chicago", slots=SLOTS, comps=COMPS,
                                     pairs={("100", "200"): "2027-01-10T14:00:00Z"})
        self.assertNotIn(("100", "200"), got)
        self.assertIn(("101", "201"), got, "only the pair the row vouches for is confirmed")

    def test_a_row_holding_another_minute_does_not_confirm_it(self):
        got = Y.default_clock_strips(ROWS, DAY, "America/Chicago", slots=SLOTS, comps=COMPS,
                                     pairs={("100", "200"): "2027-01-10T15:00:00Z"})
        self.assertIn(("100", "200"), got)

    def test_a_row_on_another_day_does_not_confirm_it(self):
        got = Y.default_clock_strips(ROWS, DAY, "America/Chicago", slots=SLOTS, comps=COMPS,
                                     pairs={("100", "200"): "2027-01-11T14:00:00Z"})
        self.assertIn(("100", "200"), got)


if __name__ == '__main__':
    unittest.main()
