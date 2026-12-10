#!/usr/bin/env python3
"""The goals reason is read from this match's score, not inherited from the previous build.

A Tunisian league fixture ended 1-0 with no goal list and `absent.goals = removed_unwitnessed`: a sentence about
the previous build standing on a row that shows a score with nothing behind it. The score is the fact the build
holds, so the reason is read from it in the same write: a goalless draw has no list by definition, and a match
that has scored without a list - or with fewer goals than the score - is a gap of ours and says so.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import build_match_details_feed as feed  # noqa: E402


def score(h, a):
    return {"home": h, "away": a}


def goal_row(n):
    return [{"minute": 10 + i, "side": "home", "player": "x"} for i in range(n)]


class TheReasonComesFromTheScore(unittest.TestCase):
    def test_a_goalless_draw_has_no_list_by_definition(self):
        self.assertEqual(feed.goals_absence_from_score(score(0, 0), None), "no_goals_in_a_0_0")

    def test_a_scored_match_with_no_list_is_a_gap_of_ours(self):
        self.assertEqual(feed.goals_absence_from_score(score(1, 0), None),
                         "scored_match_without_goal_list")
        self.assertEqual(feed.goals_absence_from_score(score(2, 2), []),
                         "scored_match_without_goal_list")

    def test_a_list_shorter_than_the_score_is_the_same_gap(self):
        self.assertEqual(feed.goals_absence_from_score(score(2, 1), goal_row(2)), "goals_fewer_than_score")

    def test_a_list_that_matches_the_score_needs_no_reason(self):
        self.assertIsNone(feed.goals_absence_from_score(score(1, 0), goal_row(1)))
        self.assertIsNone(feed.goals_absence_from_score(score(3, 0), goal_row(3)))

    def test_no_score_means_the_build_says_nothing(self):
        # a fixture with no score published has no basis for a claim about its goals
        self.assertIsNone(feed.goals_absence_from_score(None, None))
        self.assertIsNone(feed.goals_absence_from_score({"home": None, "away": None}, None))


class TheRowIsWrittenFromThatReason(unittest.TestCase):
    def test_the_transition_lands_in_the_same_write(self):
        # the fixture the previous build read at 0-0, now 1-0, with no goal list read this cycle
        doc = {"score": score(1, 0), "absent": {"goals": "removed_unwitnessed"}}
        feed.apply_goals_absence(doc)
        self.assertEqual(doc["absent"]["goals"], "scored_match_without_goal_list")
        self.assertIn("1-0", doc["absent_reason"]["goals"])

    def test_a_published_list_clears_the_reason_it_used_to_carry(self):
        doc = {"score": score(1, 0), "goals": goal_row(1),
               "absent": {"goals": "scored_match_without_goal_list"},
               "absent_reason": {"goals": "old sentence"}}
        feed.apply_goals_absence(doc)
        self.assertNotIn("goals", doc["absent"])
        self.assertNotIn("goals", doc["absent_reason"])

    def test_a_goalless_draw_keeps_the_score_reason_and_no_sentence_of_alarm(self):
        doc = {"score": score(0, 0), "absent": {"goals": "removed_unwitnessed"}}
        feed.apply_goals_absence(doc)
        self.assertEqual(doc["absent"]["goals"], "no_goals_in_a_0_0")

    def test_a_row_with_no_score_keeps_the_reason_it_had(self):
        doc = {"absent": {"goals": "probed_empty"}}
        feed.apply_goals_absence(doc)
        self.assertEqual(doc["absent"]["goals"], "probed_empty")

    def test_the_two_gap_states_are_counted_as_defects(self):
        # not a coverage statement: field_state has to report these as `missing`, which is what the index and the
        # gate count as a defect
        self.assertEqual(feed.field_state(False, "scored_match_without_goal_list"), "missing")
        self.assertEqual(feed.field_state(False, "goals_fewer_than_score"), "missing")
        self.assertEqual(feed.field_state(False, "no_goals_in_a_0_0"), "checked_absent")


class TheCentrePublishesWhatThisBuildDoesNot(unittest.TestCase):
    """Six served rows said `goals_missing` while match_center.json listed the same goals.

    Measured 2026-12-10: 2026-12-09|20:00|ys:9825|ys:8633 published 2-4 with no details goal list and
    `absent.goals = goals_fewer_than_score`, while the centre carried the same goals with `two_source_agree` on
    every entry. One fact, two served answers. The reason may describe this build's block; it may not say the goals
    do not exist.
    """

    KEY = '2026-12-09|20:00|ys:9825|ys:8633'

    def setUp(self):
        self._was = feed._CENTRE_GOAL_COUNTS
        feed._CENTRE_GOAL_COUNTS = {}

    def tearDown(self):
        feed._CENTRE_GOAL_COUNTS = self._was

    def test_a_list_the_centre_publishes_is_not_a_missing_list(self):
        feed._CENTRE_GOAL_COUNTS = {self.KEY: 6}
        self.assertEqual(feed.goals_absence_from_score(score(2, 4), None, self.KEY),
                         'goals_published_in_centre')

    def test_the_sentence_names_the_centre_and_claims_no_gap(self):
        feed._CENTRE_GOAL_COUNTS = {self.KEY: 6}
        doc = {'match_key': self.KEY, 'score': score(2, 4), 'absent': {}}
        feed.apply_goals_absence(doc)
        self.assertEqual(doc['absent']['goals'], 'goals_published_in_centre')
        self.assertIn('6 goal(s)', doc['absent_reason']['goals'])
        self.assertNotIn('gap is ours', doc['absent_reason']['goals'])

    def test_no_centre_list_keeps_the_gap_this_build_knows(self):
        self.assertEqual(feed.goals_absence_from_score(score(1, 0), None, self.KEY),
                         'scored_match_without_goal_list')

    def test_a_goalless_draw_stays_a_goalless_draw(self):
        feed._CENTRE_GOAL_COUNTS = {self.KEY: 3}
        self.assertEqual(feed.goals_absence_from_score(score(0, 0), None, self.KEY), 'no_goals_in_a_0_0')

    def test_the_block_is_still_counted_as_missing_here(self):
        # the details document really has no block; the reason is honest, the absence is still a gap of this file
        self.assertEqual(feed.field_state(False, 'goals_published_in_centre'), 'missing')


if __name__ == "__main__":
    unittest.main()
