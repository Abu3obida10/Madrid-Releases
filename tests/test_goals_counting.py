"""len(goals(page)) is the number of goals the score counts.

2026-12-08 (parent 11:26): the Aalesund page reads 1-4 and carries six goal events, one of them typed
\u0647\u062f\u0641 \u0645\u0644\u063a\u064a. Counting the list counted the disallowed goal and published 2-4. The parser now
returns the goals that count unless a caller asks for the disallowed ones too, so the mistake is impossible
rather than detectable.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

import build_match_scorers as S  # noqa: E402

PAGE = """
<div class="match-event-item goal for-team-a"><a href="#" event_name="\u0647\u062f\u0641" min="12" player_a="\u0623"></a></div>
<div class="match-event-item goal for-team-b"><a href="#" event_name="\u0647\u062f\u0641" min="3" player_a="\u0628"></a></div>
<div class="match-event-item goal-x for-team-a"><a href="#" event_name="\u0647\u062f\u0641 \u0645\u0644\u063a\u064a" min="54" player_a="\u062c"></a></div>
<div class="match-event-item goal for-team-b"><a href="#" event_name="\u0636\u0631\u0628\u0629 \u062c\u0632\u0627\u0621" min="80" player_a="\u062f"></a></div>
<div class="match-event-item goal for-team-a"><a href="#" event_name="\u0647\u062f\u0641 \u0641\u064a \u0645\u0631\u0645\u0627\u0647" min="85" player_a="\u0647"></a></div>
"""


class TheDefaultIsTheGoalsThatCount(unittest.TestCase):
    def test_the_disallowed_goal_is_not_in_the_default_list(self):
        got = S.goals(PAGE)
        self.assertEqual(len(got), 4)
        self.assertNotIn('disallowed', [g['type'] for g in got])
        self.assertEqual(S.goal_count(got, 'home'), 2)
        self.assertEqual(S.goal_count(got, 'away'), 2)

    def test_len_of_the_default_list_is_the_score(self):
        got = S.goals(PAGE)
        self.assertEqual(len(got), S.goal_count(got, 'home') + S.goal_count(got, 'away'))

    def test_a_caller_that_draws_the_list_can_ask_for_the_disallowed_ones(self):
        got = S.goals(PAGE, include_disallowed=True)
        self.assertEqual(len(got), 5)
        self.assertEqual([g['minute'] for g in got if g['type'] == 'disallowed'], [54])

    def test_a_penalty_and_an_own_goal_still_count(self):
        got = S.goals(PAGE)
        self.assertEqual(sorted(g['type'] for g in got), ['normal', 'normal', 'own', 'penalty'])


if __name__ == '__main__':
    unittest.main()
