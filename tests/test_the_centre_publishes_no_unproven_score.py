"""A score nobody can prove is not published as a number, on the centre either.

The details document dropped it and the centre kept it, so the hero still drew 0-1 for
2026-12-10|17:45|ys:9752|ys:7758 while the source it named says 2-0. Labelling the row unverified and leaving the
number is not the fix: every reader draws what it finds.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import build_match_center as b  # noqa: E402


class UnprovenScore(unittest.TestCase):
    def test_an_unverified_score_loses_the_number_and_keeps_the_reason(self):
        rows = [{'match_key': 'k', 'score_source_state': 'unverified', 'score_home': 0, 'score_away': 1,
                 'score': {'home': 0, 'away': 1, 'source': 'unverified'}}]
        self.assertEqual(b.drop_an_unverified_score_from_the_centre(rows), 1)
        r = rows[0]
        self.assertNotIn('score', r)
        self.assertIsNone(r['score_home'])
        self.assertIsNone(r['score_away'])
        self.assertEqual(r['score_absent']['state'], 'unverified')
        self.assertEqual(r['score_was']['home'], 0)

    def test_a_sourced_score_is_untouched(self):
        rows = [{'match_key': 'k', 'score_source_state': 'sourced', 'score_home': 2, 'score_away': 0,
                 'score': {'home': 2, 'away': 0, 'source': 'filgoal'}}]
        self.assertEqual(b.drop_an_unverified_score_from_the_centre(rows), 0)
        self.assertEqual(rows[0]['score_home'], 2)

    def test_a_row_that_makes_no_claim_is_untouched(self):
        rows = [{'match_key': 'k', 'score_home': 1, 'score_away': 0}]
        self.assertEqual(b.drop_an_unverified_score_from_the_centre(rows), 0)
        self.assertEqual(rows[0]['score_home'], 1)


if __name__ == '__main__':
    unittest.main()
