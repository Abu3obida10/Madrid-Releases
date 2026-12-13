"""A goal list under a fixture that has not started, and a score read from the goals.

Two rules, one cycle:

* a match that has not started has no goals. Measured on the 806 served documents at 2026-12-13T10:04Z: one carried
  three goals under `not_started` (`2027-01-05|15:00|ys:178268|ys:101745`), none of them naming a page and dated
  2026-12-10, which reads as another fixture's list between the same two clubs.
* the screen closed the goals block when the score was missing, so a match whose score the centre withdrew drew
  neither. The score is now read from the goal list the document publishes, labelled `from_goals`, and only when
  every goal names its side.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import build_match_details_feed as f  # noqa: E402


def goal(side, minute=10):
    return {'minute': minute, 'team': side, 'player_ar': 'لاعب', 'type': 'goal'}


class NotStartedHasNoGoals(unittest.TestCase):
    def test_a_goal_list_under_a_match_that_has_not_started_is_removed_with_its_reason(self):
        doc = {'match_key': 'k', 'status': 'not_started', 'goals': [goal('home'), goal('home', 45), goal('home', 73)]}
        self.assertEqual(f.apply_goals_absence(doc), 'not_started_has_no_goals')
        self.assertEqual(doc['goals'], [])
        self.assertEqual(doc['absent']['goals'], 'not_started_has_no_goals')
        self.assertIn('has not started', doc['absent_reason']['goals'])

    def test_scheduled_and_tbd_are_the_same_state(self):
        for status in ('scheduled', 'TBD', 'Not_Started'):
            doc = {'match_key': 'k', 'status': status, 'goals': [goal('away')]}
            self.assertEqual(f.apply_goals_absence(doc), 'not_started_has_no_goals', status)
            self.assertEqual(doc['goals'], [], status)

    def test_a_finished_match_keeps_its_goals(self):
        doc = {'match_key': 'k', 'status': 'finished', 'score': {'home': 1, 'away': 0}, 'goals': [goal('home')]}
        f.apply_goals_absence(doc)
        self.assertEqual(len(doc['goals']), 1)
        self.assertNotEqual(doc.get('absent', {}).get('goals'), 'not_started_has_no_goals')

    def test_a_document_with_no_status_is_untouched(self):
        doc = {'match_key': 'k', 'goals': [goal('home')]}
        f.apply_goals_absence(doc)
        self.assertEqual(len(doc['goals']), 1)


class ScoreFromTheGoals(unittest.TestCase):
    def test_the_goals_state_the_score_when_the_row_states_none(self):
        doc = {'match_key': 'k', 'status': 'finished',
               'goals': [goal('home', 3), goal('home', 10), goal('home', 32), goal('home', 75), goal('home', 90)]}
        self.assertEqual(f.score_from_the_goals(doc, {'score_home': None, 'score_away': None}), 'filled')
        self.assertEqual((doc['score']['home'], doc['score']['away']), (5, 0))
        self.assertEqual(doc['score']['score_state'], 'from_goals')
        self.assertNotIn('verified_url', doc['score'])
        self.assertIn('no score', doc['score']['reason'])

    def test_both_sides_are_counted(self):
        doc = {'match_key': 'k', 'goals': [goal('home', 10), goal('away', 20), goal('home', 30), goal('away', 40)]}
        self.assertEqual(f.score_from_the_goals(doc, {}), 'filled')
        self.assertEqual((doc['score']['home'], doc['score']['away']), (2, 2))

    def test_a_row_that_states_a_score_is_not_second_guessed(self):
        doc = {'match_key': 'k', 'goals': [goal('home')]}
        self.assertEqual(f.score_from_the_goals(doc, {'score_home': 0, 'score_away': 1}), 0)
        self.assertNotIn('score', doc)

    def test_a_document_that_already_carries_a_score_is_left_alone(self):
        doc = {'match_key': 'k', 'score': {'home': 0, 'away': 2, 'verified_url': 'u'}, 'goals': [goal('home')]}
        self.assertEqual(f.score_from_the_goals(doc, {}), 0)
        self.assertEqual(doc['score']['away'], 2)

    def test_a_goal_that_does_not_name_its_side_makes_no_score(self):
        doc = {'match_key': 'k', 'goals': [goal('home'), {'minute': 45, 'team': None, 'type': 'goal'}]}
        self.assertEqual(f.score_from_the_goals(doc, {}), 'incomplete')
        self.assertNotIn('score', doc)
        self.assertEqual(doc['absent']['score_state'], 'from_goals_incomplete')
        self.assertIn('do not say which side scored', doc['absent']['score'])

    def test_a_fixture_that_has_not_started_makes_no_score_from_its_goals(self):
        # 2027-01-05|15:00|ys:178268|ys:101745: three stray goals under `not_started` became 3-0 when this ran alone.
        doc = {'match_key': 'k', 'status': 'not_started', 'goals': [goal('home'), goal('home', 45), goal('home', 73)]}
        self.assertEqual(f.score_from_the_goals(doc, {}), 0)
        self.assertNotIn('score', doc)

    def test_a_missed_penalty_is_not_a_goal(self):
        # 2026-12-10|12:30|ys:150414|ys:582739 (أبها x الرياض): one `penalty_missed` at 90' published 1-0 over the
        # 0-0 the centre holds. The row is not a goal, it is not counted, and it is named on the score.
        doc = {'match_key': 'k', 'status': 'finished',
               'goals': [goal('home', 40), {'minute': 90, 'team': 'home', 'player_ar': 'لاعب',
                                            'type': 'penalty_missed'}]}
        self.assertEqual(f.score_from_the_goals(doc, {'score_home': None, 'score_away': None}), 'filled')
        self.assertEqual((doc['score']['home'], doc['score']['away']), (1, 0))
        self.assertEqual(doc['score']['score_ignored_types'], {'penalty_missed': 1})

    def test_a_list_of_nothing_but_a_missed_penalty_is_the_centres_0_0(self):
        # أبها x الرياض: the only row is a missed penalty and the centre last held 0-0, so 0-0 is what the document
        # states - and the row it ignored is named.
        doc = {'match_key': 'k', 'status': 'finished',
               'goals': [{'minute': 90, 'team': 'home', 'type': 'penalty_missed'}]}
        self.assertEqual(f.score_from_the_goals(doc, {'score_home': None, 'score_away': None,
                                                     'score_was': {'home': 0, 'away': 0}}), 'filled')
        self.assertEqual((doc['score']['home'], doc['score']['away']), (0, 0))
        self.assertEqual(doc['score']['score_ignored_types'], {'penalty_missed': 1})

    def test_a_list_of_nothing_but_a_missed_penalty_with_no_score_anywhere_makes_no_score(self):
        doc = {'match_key': 'k', 'status': 'finished',
               'goals': [{'minute': 90, 'team': 'home', 'type': 'penalty_missed'}]}
        self.assertEqual(f.score_from_the_goals(doc, {'score_home': None, 'score_away': None}), 'incomplete')
        self.assertNotIn('score', doc)
        self.assertEqual(doc['absent']['score_state'], 'from_goals_incomplete')
        self.assertIn('penalty_missed', doc['absent']['score'])

    def test_a_disallowed_goal_is_not_a_goal(self):
        doc = {'match_key': 'k', 'status': 'finished',
               'goals': [{'minute': 12, 'team': 'away', 'type': 'goal_disallowed'}]}
        self.assertEqual(f.score_from_the_goals(doc, {}), 'incomplete')
        self.assertNotIn('score', doc)

    def test_a_list_that_cannot_account_for_the_centres_score_makes_no_score(self):
        # 2026-12-11|14:50|ys:1523706|ys:2529 (الخلود x الهلال): one goal row, the centre last held 2-2, and the
        # document published 1-0. A partial list is not a score.
        doc = {'match_key': 'k', 'status': 'finished', 'goals': [goal('home', 33)]}
        self.assertEqual(f.score_from_the_goals(doc, {'score_home': None, 'score_away': None,
                                                     'score_was': {'home': 2, 'away': 2}}), 'incomplete')
        self.assertNotIn('score', doc)
        self.assertEqual(doc['absent']['score_state'], 'from_goals_incomplete')
        self.assertIn('1-0', doc['absent']['score'])
        self.assertIn('2-2', doc['absent']['score'])

    def test_a_list_that_matches_the_centres_last_score_publishes(self):
        doc = {'match_key': 'k', 'status': 'finished', 'goals': [goal('home', 33), goal('away', 51)]}
        self.assertEqual(f.score_from_the_goals(doc, {'score_home': None, 'score_away': None,
                                                     'score_was': {'home': 1, 'away': 1}}), 'filled')
        self.assertEqual((doc['score']['home'], doc['score']['away']), (1, 1))
        self.assertNotIn('score_ignored_types', doc['score'])

    def test_no_goals_is_not_a_score(self):
        doc = {'match_key': 'k', 'goals': []}
        self.assertEqual(f.score_from_the_goals(doc, {}), 0)
        self.assertNotIn('score', doc)


if __name__ == '__main__':
    unittest.main()
