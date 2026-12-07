"""The final score is written once. A later read that disagrees is recorded and ignored, never applied.

Owner 2026-12-07 via parent: a score that changes after the final whistle cannot be checked by anyone looking at a card
that already said something else. Hand-applied against a667b908; these tests cover both halves of that patch.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
from live_from_lane import apply_lane  # noqa: E402


def row(k, **kw):
    r = {'match_key': k, 'status': 'live', 'minute': "80'", 'score_home': None, 'score_away': None}
    r.update(kw)
    return r


def lane_for(k, status, h, a, **kw):
    m = {'status': status, 'home_goals': h, 'away_goals': a, 'confidence': {'score': 'confirmed'},
         'status_source': '365scores'}
    m.update(kw)
    return {'generated_utc': '2026-12-07T21:00:00Z', 'matches': {k: m}}


class WritesOnce(unittest.TestCase):
    def test_a_first_final_read_is_recorded(self):
        live = {'rows': [row('a')]}
        apply_lane(live, lane_for('a', 'FT', 2, 1), 'N')
        r = live['rows'][0]
        self.assertEqual(r['score_final'], {'home': 2, 'away': 1, 'source': '365scores',
                                            'at': '2026-12-07T21:00:00Z'})

    def test_a_later_read_cannot_replace_it(self):
        live = {'rows': [row('a', score_home=2, score_away=1,
                             score_final={'home': 2, 'away': 1, 'source': '365scores', 'at': 'T0'})]}
        apply_lane(live, lane_for('a', 'FT', 3, 1), 'N')
        r = live['rows'][0]
        self.assertEqual(r['score_final'], {'home': 2, 'away': 1, 'source': '365scores', 'at': 'T0'})
        self.assertEqual((r['score_home'], r['score_away']), (2, 1), 'the recorded score stays on the row')
        self.assertEqual(r['score_final_refused']['home'], 3)
        self.assertEqual(r['score_final_refused']['away'], 1)
        self.assertIn('2-1', r['score_final_refused']['note'])

    def test_the_same_score_again_is_not_a_refusal(self):
        live = {'rows': [row('a', score_home=2, score_away=1,
                             score_final={'home': 2, 'away': 1, 'source': '365scores', 'at': 'T0'})]}
        apply_lane(live, lane_for('a', 'FT', 2, 1), 'N')
        self.assertNotIn('score_final_refused', live['rows'][0])
        self.assertEqual(live['rows'][0]['score_final']['at'], 'T0')

    def test_a_live_read_never_writes_a_final(self):
        live = {'rows': [row('a')]}
        apply_lane(live, lane_for('a', 'LIVE', 1, 0), 'N')
        self.assertNotIn('score_final', live['rows'][0])

    def test_a_final_is_written_after_a_live_read_of_the_same_match(self):
        live = {'rows': [row('a')]}
        apply_lane(live, lane_for('a', 'LIVE', 1, 0), 'N')
        apply_lane(live, lane_for('a', 'FT', 2, 0), 'N')
        self.assertEqual(live['rows'][0]['score_final'], {'home': 2, 'away': 0, 'source': '365scores',
                                                          'at': '2026-12-07T21:00:00Z'})

    def test_an_aet_status_does_not_reach_the_score_block_at_all_today(self):
        # The status chain in apply_lane has no branch for AET: it is neither FT nor LIVE nor a lane_status word, so
        # the row never gets as far as a score. The final-status list includes AET so that the day that branch exists
        # the score is recorded once; this test pins today's behaviour rather than the intention.
        live = {'rows': [row('a')]}
        apply_lane(live, lane_for('a', 'AET', 1, 1), 'N')
        self.assertNotIn('score_final', live['rows'][0])
