#!/usr/bin/env python3
"""A disputed score publishes with the disagreement on it, instead of dropping the fixture's events.

2026-12-13 (parent): three of the six rows the events lane refused were refused because 365's
`/web/games/results/` gave a different score than the centre (Lecce 0-1 vs 0-2, Dortmund 4-2 vs 5-2,
Lazio 2-1 vs 2-2). Refusing the row gave the fixture zero events - a disputed score shown as nothing at
all. The centre's number is not changed; the other number is recorded beside it with the endpoint that
said it, when, and the one piece of evidence already in the row: how many goal events it carries.
"""
import importlib.util
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
_spec = importlib.util.spec_from_file_location('build_match_events',
                                               os.path.join(ROOT, 'scripts', 'build_match_events.py'))
B = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(B)


class TheConflictIsRecordedNotHidden(unittest.TestCase):
    def test_both_numbers_and_the_endpoint_that_said_the_other_one(self):
        c = B.build_score_conflict([2, 2], [2, 1], 2, '2026-12-13T17:00:00Z', 'live-lane/365scores')
        self.assertEqual(c['ours'], [2, 2])
        self.assertEqual(c['theirs'], [2, 1])
        self.assertEqual(c['theirs_source'], '365 webws /web/games/results/')
        self.assertEqual(c['theirs_read_at'], '2026-12-13T17:00:00Z')
        self.assertEqual(c['ours_source'], 'live-lane/365scores')

    def test_the_goal_events_side_with_the_theirs_number_is_named(self):
        # 2 goals in the row, theirs is 0-1 (1 goal), ours is 0-2 (2 goals): the events agree with ours
        self.assertEqual(B.build_score_conflict([0, 2], [0, 1], 2, 'x')['scorer_count_agrees_with'], 'ours')

    def test_the_goal_events_side_with_our_number_is_named(self):
        self.assertEqual(B.build_score_conflict([1, 0], [2, 0], 2, 'x')['scorer_count_agrees_with'], 'theirs')

    def test_neither_side_matching_is_named_as_neither(self):
        # the measured Lazio case: 2 goal events, ours 2-2 (4), theirs 2-1 (3)
        c = B.build_score_conflict([2, 2], [2, 1], 2, 'x')
        self.assertIsNone(c['scorer_count_agrees_with'])
        self.assertEqual(c['goal_events'], 2)

    def test_a_null_side_does_not_crash_the_sum(self):
        c = B.build_score_conflict([None, None], [1, 1], 2, 'x')
        self.assertEqual(c['scorer_count_agrees_with'], 'theirs')


class TheBuilderPublishesInsteadOfRefusing(unittest.TestCase):
    """The refusal branch is gone: the row is built and carries the conflict."""

    def test_the_score_mismatch_branch_no_longer_skips_the_row(self):
        src = open(os.path.join(ROOT, 'scripts', 'build_match_events.py'), encoding='utf-8').read()
        self.assertNotIn("'reason': 'score moved: 365 %s vs centre %s'", src)
        self.assertIn("row['score_conflict'] = build_score_conflict(", src)


if __name__ == '__main__':
    unittest.main()
