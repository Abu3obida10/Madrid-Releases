"""A goal count counts goals, and a row that publishes no list says why.

Owner 2026-12-15 12:12 Cairo (parent): 173 finished rows carried a score above zero and no list, and the reasons were
ours, not the source's. Two of them are pinned here:

  - a list looked longer than its score because an entry that is not a goal was counted with the goals. Measured on
    the published files: the scorer lists carry `goal`, `penalty_goal`, `own_goal` and `penalty_missed`, and a missed
    penalty is an event, not a goal. A count that includes it withholds a list that adds up;
  - a row that publishes no list said nothing about why. Absence without a reason is the complaint itself, so every
    finished row with no list carries `goals_withheld.reason`, even when the reason is that no source stated one.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_match_center as bc  # noqa: E402


def row(score=(2, 1), home=None, away=None):
    return {'match_key': 'k', 'status': 'finished', 'score_home': score[0], 'score_away': score[1],
            'scorers': {'home': list(home or []), 'away': list(away or [])}}


def goal(name, type_='goal'):
    return {'player': name, 'minute': 1, 'type': type_}


class AGoalCountCountsGoals(unittest.TestCase):
    def test_a_missed_penalty_is_not_counted_against_the_score(self):
        r = row((2, 1), home=[goal('أ'), goal('ب'), goal('ج', 'penalty_missed')], away=[goal('د')])
        bc.annotate_goals_state([r])
        self.assertEqual('recorded', r['goals_state'])
        self.assertEqual(1, r['goals_not_goals_removed'])
        self.assertEqual(2, len(r['scorers']['home']))
        self.assertNotIn('goals_withheld', r)

    def test_a_disallowed_goal_is_not_counted(self):
        # measured on the served centre at 10:02:36Z, row 2026-12-01|10:00|ys:109373|ys:198616: the withheld list
        # held a `disallowed` entry at minute 82 and the score was 2-1.
        r = row((2, 1), home=[goal('أ'), goal('ب'), goal('ج', 'disallowed')], away=[goal('د')])
        bc.annotate_goals_state([r])
        self.assertEqual('recorded', r['goals_state'])
        self.assertEqual(1, r['goals_not_goals_removed'])
        self.assertEqual(2, len(r['scorers']['home']))
        self.assertNotIn('goals_withheld', r)

    def test_own_goals_and_penalties_still_count(self):
        r = row((1, 2), home=[goal('أ', 'penalty_goal')], away=[goal('ب', 'own_goal'), goal('ج')])
        bc.annotate_goals_state([r])
        self.assertEqual('recorded', r['goals_state'])
        self.assertNotIn('goals_not_goals_removed', r)

    def test_a_row_that_publishes_no_list_says_why(self):
        r = row((1, 1))
        bc.annotate_goals_state([r])
        self.assertEqual('missing', r['goals_state'])
        self.assertEqual('no_goal_list_stated_by_any_source_read', r['goals_withheld']['reason'])
        self.assertEqual(2, r['goals_withheld']['score_total'])

    def test_a_row_with_a_written_absence_keeps_its_own_reason(self):
        r = row((1, 1))
        r['absent'] = {'goals': 'not_published'}
        bc.annotate_goals_state([r])
        self.assertEqual('not_recorded', r['goals_state'])
        self.assertEqual('not_published', r['goals_withheld']['reason'])

    def test_a_zero_zero_row_needs_no_reason(self):
        r = row((0, 0))
        bc.annotate_goals_state([r])
        self.assertEqual('zero_zero', r['goals_state'])
        self.assertNotIn('goals_withheld', r)


if __name__ == '__main__':
    unittest.main()
