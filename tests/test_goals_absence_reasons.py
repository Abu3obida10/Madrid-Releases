#!/usr/bin/env python3
"""A missing goal list says which kind of absence it is.

Owner 2026-12-09 (parent 19:02): `scored_match_without_goal_list` covered two different facts and the screen
showed the same thing for both - a fixture whose goals a page states and we never read (`goals_missing`, our
gap, fixable by reading), and a fixture whose goals no source states at all (`source_does_not_cover`, the
source's gap). A third case had no reason at all: a list with more goals than the score, which
`goals_reconcile` refuses to publish and which until now left the row saying nothing.

The record of the reads is `data/goals_page_reads.json`: per fixture, the pages read, when, and how many goal
events each carried. A fixture with no entry was not read, and then this build keeps its old wording rather
than claiming coverage it never checked.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'scripts'))

import build_match_details_feed as b  # noqa: E402


def with_reads(mapping):
    """Point the builder at a fixed reads record for one test."""
    b._GOALS_READS = mapping


class GoalsAbsence(unittest.TestCase):
    def tearDown(self):
        b._GOALS_READS = None

    def test_a_list_longer_than_the_score_has_a_reason(self):
        with_reads({})
        self.assertEqual(b.goals_absence_from_score({'home': 2, 'away': 2}, [1, 2, 3, 4, 5]),
                         'goals_more_than_score')

    def test_a_short_list_keeps_its_own_reason(self):
        with_reads({})
        self.assertEqual(b.goals_absence_from_score({'home': 2, 'away': 2}, [1, 2, 3]),
                         'goals_fewer_than_score')

    def test_a_page_that_states_goals_makes_the_gap_ours(self):
        with_reads({'k1': {'pages': [{'url': 'u', 'read_at_utc': 't', 'goal_events': 4}]}})
        self.assertEqual(b.goals_absence_from_score({'home': 2, 'away': 2}, [], 'k1'), 'goals_missing')

    def test_no_page_listing_a_goal_is_the_sources_gap(self):
        with_reads({'k1': {'pages': [{'url': 'u', 'read_at_utc': 't', 'goal_events': 0},
                                     {'url': 'u2', 'read_at_utc': 't2', 'goal_events': 0}]}})
        self.assertEqual(b.goals_absence_from_score({'home': 3, 'away': 1}, [], 'k1'), 'source_does_not_cover')

    def test_one_page_with_a_goal_beats_another_with_none(self):
        with_reads({'k1': {'pages': [{'url': 'u', 'read_at_utc': 't', 'goal_events': 0},
                                     {'url': 'u2', 'read_at_utc': 't2', 'goal_events': 2}]}})
        self.assertEqual(b.goals_absence_from_score({'home': 1, 'away': 1}, [], 'k1'), 'goals_missing')

    def test_no_read_keeps_the_old_wording(self):
        with_reads({})
        self.assertEqual(b.goals_absence_from_score({'home': 1, 'away': 0}, [], 'k1'),
                         'scored_match_without_goal_list')

    def test_a_goalless_draw_is_still_a_goalless_draw(self):
        with_reads({'k1': {'pages': [{'url': 'u', 'read_at_utc': 't', 'goal_events': 0}]}})
        self.assertEqual(b.goals_absence_from_score({'home': 0, 'away': 0}, [], 'k1'), 'no_goals_in_a_0_0')

    def test_no_score_says_nothing(self):
        with_reads({})
        self.assertIsNone(b.goals_absence_from_score(None, []))


class Vocabulary(unittest.TestCase):
    def test_the_three_new_reasons_are_coverage_statements(self):
        for token in ('goals_missing', 'source_does_not_cover', 'goals_more_than_score'):
            self.assertIn(token, b.CHECKED_ABSENT_REASONS)

    def test_the_gate_reads_them_as_states_not_unknowns(self):
        for token in ('goals_missing', 'source_does_not_cover', 'goals_more_than_score'):
            self.assertIn(token, b.UNKNOWN_STATES)

    def test_every_reason_has_a_sentence(self):
        for token in ('goals_missing', 'source_does_not_cover', 'goals_more_than_score'):
            self.assertIn(token, b.GOALS_ABSENT_SENTENCES)

    def test_the_reads_file_is_a_record_of_reads(self):
        doc = b.load(b.GOALS_READS_FILE) or {}
        self.assertIn('matches', doc)
        for key, entry in doc['matches'].items():
            self.assertTrue(entry.get('pages'), key)
            for page in entry['pages']:
                self.assertTrue(page.get('url'), key)
                self.assertTrue(page.get('read_at_utc'), key)
                self.assertIsInstance(page.get('goal_events'), int)


if __name__ == '__main__':
    unittest.main()
