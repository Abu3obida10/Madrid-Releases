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


CORRECTION = {'match_key': 'a', 'home': 1, 'away': 0, 'source': '365scores',
              'source_url': 'https://www.ysscores.com/ar/match/1/x-vs-y',
              'read_at_utc': '2026-12-17T20:00:00Z',
              'superseded': {'home': 0, 'away': 1, 'source': 'live-lane/365scores',
                             'as_of': '2026-12-17T17:34:54Z'}}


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


class ADocumentedCorrectionIsTheOnlyThingThatMovesAFinal(unittest.TestCase):
    """2026-12-17 (parent 20:28 EET): the lock stays, and the record that is allowed through it is the correction.

    The centre, the scorers and the events builder already read data/score_corrections.json. This lane did not, so a
    correction applied on the centre came back wrong on the next cycle when the lane wrote the number it had refused.
    """

    def test_a_correction_replaces_a_locked_final_and_keeps_what_it_replaced(self):
        live = {'rows': [row('a', score_home=0, score_away=1,
                             score_final={'home': 0, 'away': 1, 'source': '365scores', 'at': 'T0'})]}
        apply_lane(live, lane_for('a', 'FT', 0, 1), 'N', corrections={'a': CORRECTION})
        r = live['rows'][0]
        self.assertEqual((r['score_final']['home'], r['score_final']['away']), (1, 0),
                         'the documented correction is the final')
        self.assertEqual((r['score_home'], r['score_away']), (1, 0), 'and the row carries it as its score')
        self.assertEqual(r['score_superseded']['home'], 0, 'what it replaced stays on the row')
        self.assertEqual(r['score_superseded']['away'], 1)
        self.assertEqual(r['score_final']['corrected_from'], CORRECTION['source_url'])

    def test_a_read_that_disagrees_with_the_correction_is_recorded_and_loses(self):
        live = {'rows': [row('a', score_final={'home': 1, 'away': 0, 'source': '365scores', 'at': 'T0'})]}
        apply_lane(live, lane_for('a', 'FT', 0, 1), 'N', corrections={'a': CORRECTION})
        r = live['rows'][0]
        self.assertEqual((r['score_home'], r['score_away']), (1, 0),
                         'the read does not replace the corrected score')
        self.assertEqual((r['score_final_refused']['home'], r['score_final_refused']['away']), (0, 1))
        self.assertIn('score_corrections.json', r['score_final_refused']['note'])

    def test_a_correction_writes_the_final_it_names_when_the_row_holds_none(self):
        live = {'rows': [row('a')]}
        apply_lane(live, lane_for('a', 'FT', 0, 1), 'N', corrections={'a': CORRECTION})
        r = live['rows'][0]
        self.assertEqual((r['score_final']['home'], r['score_final']['away']), (1, 0))
        self.assertEqual(r['score_final']['at'], CORRECTION['read_at_utc'],
                         'the final carries the read the corrected value came from')
        self.assertEqual(r['score']['verified_url'], CORRECTION['source_url'],
                         'and the score block names the page it can be checked on')

    def test_a_match_with_no_correction_is_locked_exactly_as_before(self):
        live = {'rows': [row('a', score_home=2, score_away=1,
                             score_final={'home': 2, 'away': 1, 'source': '365scores', 'at': 'T0'})]}
        apply_lane(live, lane_for('a', 'FT', 3, 1), 'N', corrections={})
        r = live['rows'][0]
        self.assertEqual((r['score_home'], r['score_away']), (2, 1))
        self.assertNotIn('score_superseded', r)
        self.assertEqual(r['score_final_refused']['home'], 3)


class ACorrectionAppliesToARowTheLaneHasNoTickFor(unittest.TestCase):
    """The path the patch looked dead on: 2026-12-17 (parent 21:03 EET).

    `live_from_lane.py` skipped every row the lane has no tick for, before it read the corrections file - and the five
    corrected fixtures are not in the lane's ticks at all, so the correction never ran for them. The row kept the wrong
    number while the centre carried the right one. This is the real path, not a fixture that injects an old tick.
    """

    def test_a_finished_row_with_no_tick_and_a_correction_takes_the_corrected_score(self):
        live = {'rows': [row('a', status='finished', score_home=0, score_away=1,
                             score={'home': 0, 'away': 1, 'source': 'live-lane/365scores',
                                    'as_of': '2026-12-10T22:58:36Z'})]}
        empty_lane = {'generated_utc': '2026-12-17T21:00:00Z', 'matches': {}}
        apply_lane(live, empty_lane, 'N', corrections={'a': CORRECTION})
        r = live['rows'][0]
        self.assertEqual((r['score_home'], r['score_away']), (1, 0), 'the correction decides the row')
        self.assertEqual(r['score']['verified_url'], CORRECTION['source_url'])
        self.assertEqual(r['score_superseded']['home'], 0, 'and what it replaced stays on the row')
        self.assertEqual(r['score_superseded']['away'], 1)

    def test_a_row_with_no_tick_and_no_correction_is_still_skipped(self):
        live = {'rows': [row('b', status='finished', score_home=0, score_away=1)]}
        apply_lane(live, {'generated_utc': '2026-12-17T21:00:00Z', 'matches': {}}, 'N', corrections={})
        r = live['rows'][0]
        self.assertEqual((r['score_home'], r['score_away']), (0, 1), 'no tick and no correction: nothing moves')
        self.assertNotIn('score_superseded', r)


class EveryFieldOfACorrectedRowAgrees(unittest.TestCase):
    """2026-12-17 (parent 21:27 EET): three shapes, and a row that lost a field is not a correct row."""

    def _apply(self, r):
        live = {'rows': [r]}
        apply_lane(live, {'generated_utc': '2026-12-17T21:00:00Z', 'matches': {}}, 'N',
                   corrections={r['match_key']: CORRECTION})
        return live['rows'][0]

    def test_the_pair_is_right_and_the_final_is_wrong(self):
        # the four historical rows: the pair was corrected, score_final still carried the old number
        r = self._apply(row('a', status='finished', score_home=1, score_away=0,
                            score_final={'home': 0, 'away': 1, 'source': '365scores', 'at': 'T0'}))
        self.assertEqual((r['score_final']['home'], r['score_final']['away']), (1, 0),
                         'a field named final may not say what the screen does not show')
        self.assertEqual((r['score_superseded']['home'], r['score_superseded']['away']), (0, 1),
                         'and the old value belongs in the superseded field, not in the final one')

    def test_the_pair_is_right_and_the_score_and_final_are_absent(self):
        # امريكا x جاميكا: 4-0 in the pair, no score block and no score_final at all
        r = self._apply(row('a', status='finished', score_home=1, score_away=0))
        self.assertEqual((r['score']['home'], r['score']['away']), (1, 0), 'the score block is written')
        self.assertEqual((r['score_final']['home'], r['score_final']['away']), (1, 0), 'and the final too')
        self.assertEqual(r['score']['as_of'], CORRECTION['read_at_utc'],
                         'as_of is the witness the correction names, not the read the wrong number came from')

    def test_a_row_with_no_correction_keeps_whatever_it_had(self):
        live = {'rows': [row('b', status='finished', score_home=2, score_away=2)]}
        apply_lane(live, {'generated_utc': '2026-12-17T21:00:00Z', 'matches': {}}, 'N', corrections={})
        self.assertNotIn('score_final', live['rows'][0])
        self.assertNotIn('score', live['rows'][0])
