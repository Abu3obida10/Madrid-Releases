"""`livescore` is the match score, and the folded 365 field is never one.

Owner 2026-12-19 (parent 17:42 EET): Brentford x Newcastle published 1-5 on the centre while the lane's own row for
the same key carried `livescore.score [1, 4]`, `home_goals 1`, `away_goals 4` AND `score_conflict.derived {1, 5}`.
The row knew the two numbers disagreed and published the derived one. The folded field's own note says it is not the
match score - it includes the shootout - so it is not a score and not a fallback either.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import live_from_lane as L  # noqa: E402


class TheScoreTheRowPublishes(unittest.TestCase):
    def test_a_disagreement_publishes_livescore_and_says_so(self):
        tick = {'livescore': {'score': [1, 4]}, 'score_365_folded_not_the_match_score': {'home': 1, 'away': 5}}
        h, a, fields = L.the_score_the_row_publishes(tick, 1, 5)
        self.assertEqual((h, a), (1, 4), 'livescore is the match score')
        self.assertEqual(fields['score_used'], 'livescore')
        self.assertTrue(fields['score_fields_disagree']['livescore'] == {'home': 1, 'away': 4})
        self.assertTrue(fields['score_fields_disagree']['was_used'] == {'home': 1, 'away': 5})
        self.assertTrue(fields['score_fields_disagree']['folded'] == {'home': 1, 'away': 5})

    def test_agreement_says_nothing_about_a_disagreement(self):
        h, a, fields = L.the_score_the_row_publishes({'livescore': {'score': [1, 4]}}, 1, 4)
        self.assertEqual((h, a), (1, 4))
        self.assertNotIn('score_fields_disagree', fields)

    def test_no_livescore_keeps_what_the_lane_gave_and_never_borrows_the_folded_one(self):
        h, a, fields = L.the_score_the_row_publishes(
            {'score_365_folded_not_the_match_score': {'home': 1, 'away': 5}}, 1, 5)
        self.assertEqual((h, a), (1, 5), 'the lane gave this; it is not replaced by a derived number')
        self.assertEqual(fields, {})

    def test_a_row_with_nothing_publishes_nothing(self):
        h, a, fields = L.the_score_the_row_publishes({}, None, None)
        self.assertEqual((h, a), (None, None), 'no score is a state, not a number to fill')
        self.assertEqual(fields, {})
