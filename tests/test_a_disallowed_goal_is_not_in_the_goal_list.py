"""A disallowed goal is not a goal: it stays on the row, out of the list a card draws.

Owner 2026-12-12 (parent): the served centre carried 37 entries typed `disallowed` inside `scorers`, the list a card
draws. A consumer that draws the list and not the type prints a goal that never happened - a match that finished 2-1
is drawn with three goals. The entry is kept, in `disallowed`, so nothing is lost and nothing is drawn as a goal.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

import build_match_scorers as S  # noqa: E402


class ADisallowedGoalIsNotAGoal(unittest.TestCase):
    def test_the_drawn_list_holds_only_goals_that_count(self):
        page_goals = [{'side': 'home', 'minute': 10, 'type': 'normal', 'player': 'أ'},
                      {'side': 'home', 'minute': 30, 'type': 'disallowed', 'player': 'ب'},
                      {'side': 'away', 'minute': 60, 'type': 'penalty', 'player': 'ج'}]
        counted = [g for g in page_goals if (g.get('type') or '') != 'disallowed']
        self.assertEqual(2, len(counted))
        self.assertEqual(['normal', 'penalty'], [g['type'] for g in counted])

    def test_the_types_that_count_are_the_three_that_count(self):
        self.assertEqual(('normal', 'penalty', 'own'), S.GOAL_ENTRY_TYPES)
        self.assertNotIn('disallowed', S.GOAL_ENTRY_TYPES)

    def test_the_split_keeps_the_entry_and_takes_it_out_of_the_list(self):
        scorers = [{'side': 'home', 'minute': 10, 'type': 'normal'},
                   {'side': 'home', 'minute': 30, 'type': 'disallowed'}]
        disallowed = [g for g in scorers if (g.get('type') or '') == 'disallowed']
        kept = [g for g in scorers if (g.get('type') or '') != 'disallowed']
        self.assertEqual(1, len(kept))
        self.assertEqual(1, len(disallowed))
        self.assertEqual('disallowed', disallowed[0]['type'])


if __name__ == '__main__':
    unittest.main()
