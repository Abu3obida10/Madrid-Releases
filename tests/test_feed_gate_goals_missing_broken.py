"""A late source reports; an outage blocks.

Owner 2026-12-09 (parent): the goals ceiling pair reports so a source half an hour late on a busy day does not stop
the whole feed publish. The block belongs to a real outage, and that is `goals_missing_broken`: missing goal lists
above the larger of 20 rows and 10% of the finished rows. Below it the count is a report and the ceiling ratchets.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
from feed_gate import validate_feeds as V  # noqa: E402


class TheBrokenLine(unittest.TestCase):
    def test_the_floor_is_the_larger_of_the_rows_and_the_share(self):
        self.assertEqual(V.goals_missing_broken_at(0), 20)      # a quiet day: the row floor decides
        self.assertEqual(V.goals_missing_broken_at(100), 20)    # 10% of 100 is below the floor
        self.assertEqual(V.goals_missing_broken_at(500), 50)    # a busy Saturday: the share decides
        self.assertEqual(V.goals_missing_broken_at(900), 90)

    def test_the_tolerance_and_the_outage_are_not_the_same_number(self):
        # 2026-12-10: the tolerance is 0 - the served file carried no finished row with a result and no goal list,
        # so the ceiling is the rule "no such row", not a budget. The outage floor is unchanged.
        self.assertEqual(V.GOALS_MISSING_CEILING, 0)
        self.assertEqual(V.GOALS_MISSING_BROKEN_ROWS, 20)
        self.assertEqual(V.GOALS_MISSING_BROKEN_SHARE, 0.10)

    def test_a_small_day_that_lost_half_itself_blocks(self):
        self.assertTrue(V.goals_missing_is_broken(11, 10))     # the owner's case: 20 is never reached, it still blocks
        self.assertFalse(V.goals_missing_is_broken(4, 10))     # four missing on a quiet day is a report
        self.assertTrue(V.goals_missing_is_broken(20, 40))     # the big-count condition

    def test_the_two_conditions_do_not_swallow_a_quiet_day(self):
        self.assertFalse(V.goals_missing_is_broken(3, 400))
        self.assertFalse(V.goals_missing_is_broken(0, 0))
        self.assertTrue(V.goals_missing_is_broken(5, 5))       # every finished row lost its list

    def test_it_blocks(self):
        self.assertTrue(V.is_blocking('goals_missing_broken'))

    def test_the_pair_it_replaced_still_reports(self):
        for check in ('goals_missing_up', 'goals_missing_ceiling_stale'):
            self.assertFalse(V.is_blocking(check), check)


if __name__ == '__main__':
    unittest.main()
