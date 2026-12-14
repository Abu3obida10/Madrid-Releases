"""`score_was` null means "the score did not move", not "the centre has no score".

Owner 2026-12-15 01:31 Cairo made `score_was` null whenever it equals the published `score`. The details feed used
`score_was` alone as the score the centre holds for a fixture, so a null there would have read as "the row states no
score" and published a goal list as the fixture's only score. The fallback below keeps the check that catches a goal
list missing goals, and keeps the reason on the row truthful about where the number came from.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import build_match_details_feed as f  # noqa: E402


def goal(side, minute=10):
    return {'minute': minute, 'team': side, 'player_ar': 'لاعب', 'type': 'goal'}


class TheCentreScoreIsReadWhenScoreWasIsNull(unittest.TestCase):
    def test_a_goal_list_missing_goals_is_still_refused_when_score_was_is_null(self):
        centre = {'score_was': None, 'score': {'home': 2, 'away': 0}}
        doc = {'match_key': 'k', 'status': 'finished', 'goals': [goal('home')]}
        self.assertEqual(f.score_from_the_goals(doc, centre), 'incomplete')
        self.assertEqual(doc['absent']['score_state'], 'from_goals_incomplete')
        self.assertIn('the centre publishes for this fixture is 2-0', doc['absent']['score'])

    def test_a_matching_goal_list_is_filled_and_says_the_numbers_agree(self):
        centre = {'score_was': None, 'score': {'home': 2, 'away': 0}}
        doc = {'match_key': 'k', 'status': 'finished', 'goals': [goal('home'), goal('home', 55)]}
        self.assertEqual(f.score_from_the_goals(doc, centre), 'filled')
        self.assertEqual((doc['score']['home'], doc['score']['away']), (2, 0))
        self.assertIn('the same numbers the centre publishes', doc['score']['reason'])

    def test_a_real_score_was_still_reads_as_the_score_the_centre_last_held(self):
        centre = {'score_was': {'home': 0, 'away': 0}, 'score': {'home': 4, 'away': 2}}
        doc = {'match_key': 'k', 'status': 'finished', 'goals': [goal('home')]}
        self.assertEqual(f.score_from_the_goals(doc, centre), 'incomplete')
        self.assertIn('last held for this fixture is 0-0', doc['absent']['score'])

    def test_a_row_with_no_score_at_all_still_says_it_states_no_score(self):
        centre = {'score_was': None, 'score': None}
        doc = {'match_key': 'k', 'status': 'finished',
               'goals': [{'minute': 30, 'team': 'home', 'player_ar': 'لاعب', 'type': 'substitution'}]}
        self.assertEqual(f.score_from_the_goals(doc, centre), 'incomplete')
        self.assertIn('states no score either', doc['absent']['score'])

    def test_an_empty_goal_list_is_not_evidence_of_a_score_at_all(self):
        centre = {'score_was': None, 'score': {'home': 1, 'away': 0}}
        doc = {'match_key': 'k', 'status': 'finished', 'goals': []}
        self.assertEqual(f.score_from_the_goals(doc, centre), 0)
        self.assertNotIn('score', doc)


if __name__ == '__main__':
    unittest.main()
