"""The list a card draws holds goals. A disallowed goal and a missed penalty are not goals.

Owner 2026-12-12 (parent): the served centre carried 37 entries typed `disallowed` and 9 typed `penalty_missed` inside
`scorers`, the list a card draws. A consumer that draws the list and not the type prints a goal that never happened - a
match that finished 2-1 is drawn with three goals. Both keep their place on the row, in `not_goals`, with their type.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

import build_match_scorers as S  # noqa: E402


class TheDrawnListHoldsGoals(unittest.TestCase):
    def test_the_types_that_count_are_the_three_that_count(self):
        self.assertEqual(('normal', 'penalty', 'own'), S.GOAL_ENTRY_TYPES)
        self.assertEqual(('disallowed', 'penalty_missed'), S.NOT_A_GOAL_TYPES)

    def test_a_disallowed_goal_and_a_missed_penalty_both_leave_the_drawn_list(self):
        scorers = [{'side': 'home', 'minute': 10, 'type': 'normal'},
                   {'side': 'home', 'minute': 30, 'type': 'disallowed'},
                   {'side': 'away', 'minute': 40, 'type': 'penalty_missed'},
                   {'side': 'away', 'minute': 70, 'type': 'penalty'}]
        kept = [g for g in scorers if (g.get('type') or '') not in S.NOT_A_GOAL_TYPES]
        moved = [g for g in scorers if (g.get('type') or '') in S.NOT_A_GOAL_TYPES]
        self.assertEqual(['normal', 'penalty'], [g['type'] for g in kept])
        self.assertEqual(['disallowed', 'penalty_missed'], [g['type'] for g in moved])

    def test_an_own_goal_stays_a_goal(self):
        self.assertIn('own', S.GOAL_ENTRY_TYPES)
        self.assertNotIn('own', S.NOT_A_GOAL_TYPES)


if __name__ == '__main__':
    unittest.main()
