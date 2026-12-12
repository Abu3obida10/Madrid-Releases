"""`minute` in match_live.json is a number the app can read, and the printed form rides beside it.

The card's clock is read with `toIntOrNull()`. The lane wrote `"18'"` into `minute`, so the number was in the file
and the read came back null; `live_ticks` covered it while a tick was fresh, and the minute disappeared the moment
the tick aged past its window. Measured on the served match_live.json at 2026-12-12: `minute` carried `"18'"`.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import live_from_lane as lane_mod


class TheMinuteIsANumber(unittest.TestCase):
    def test_the_printed_form_is_read_as_a_number(self):
        self.assertEqual(lane_mod.tick_minute("18'"), 18)
        self.assertEqual(lane_mod.tick_minute('45+2'), 45)
        self.assertIsNone(lane_mod.tick_minute(None))
        self.assertIsNone(lane_mod.tick_minute('HT'))

    def test_a_text_minute_refuses_the_write_and_says_how_many_rows_it_walked(self):
        with self.assertRaises(SystemExit) as caught:
            lane_mod.check_minutes([{'minute': "18'"}])
        self.assertIn('1 row(s) carry a minute that is not a number, of 1 walked', str(caught.exception))

    def test_a_bool_is_not_a_minute(self):
        with self.assertRaises(SystemExit):
            lane_mod.check_minutes([{'minute': True}])

    def test_numbers_and_none_pass_and_are_counted(self):
        self.assertEqual(lane_mod.check_minutes([{'minute': 18}, {'minute': None}, {'minute': 0}]), 3)


if __name__ == '__main__':
    unittest.main()
