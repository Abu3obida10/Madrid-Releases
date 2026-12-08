"""A disallowed goal is not a goal, so the Arabic-name check neither counts it nor counts it in its denominator.

The check itself is unchanged: a counted goal with no Arabic name still raises scorer_name_ar_missing.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts', 'feed_gate'))
import validate_feeds as V  # noqa: E402


def metric(scorers):
    res = {'errors': [], 'warnings': [], 'metrics': {}}
    row = {'final_score': [1, 0], 'scorers': scorers, 'scorers_state': 'parsed'}
    V.check_match_scorers(res, [('k', row)], {})
    return res['metrics']['scorer_name_ar_missing']


def g(name, type_):
    return {'player_name_ar': name, 'side': 'home', 'minute': 5, 'type': type_}


class DisallowedIsNotAGoal(unittest.TestCase):
    def test_a_normal_goal_without_an_arabic_name_still_counts(self):
        m = metric([g('محمد', 'normal'), g('', 'normal')])
        self.assertEqual(m['count'], 1)
        self.assertEqual(m['ratio'], 0.5)

    def test_a_penalty_own_and_unknown_type_without_a_name_still_count(self):
        self.assertEqual(metric([g('', 'penalty'), g('', 'own'), g('', None)])['count'], 3)

    def test_a_disallowed_goal_without_a_name_is_not_counted(self):
        self.assertEqual(metric([g('محمد', 'normal'), g('', 'disallowed')])['count'], 0)

    def test_a_disallowed_goal_is_not_in_the_denominator(self):
        m = metric([g('', 'normal'), g('محمد', 'disallowed'), g('احمد', 'disallowed')])
        self.assertEqual(m['count'], 1)
        self.assertEqual(m['ratio'], 1.0)


if __name__ == '__main__':
    unittest.main()
