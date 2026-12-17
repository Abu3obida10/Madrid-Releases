"""A row that carries a score names its source, and a pre-seed marker does not outlive the seed."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

import score_source as S  # noqa: E402


class PreseedMarkerTest(unittest.TestCase):

    def test_a_scored_row_stops_being_a_seed(self):
        row = {'state': 'preseeded_from_channels', 'status': 'finished', 'score_home': 2, 'score_away': 1}
        self.assertTrue(S.take_preseed_marker(row))
        self.assertNotIn('state', row)

    def test_a_live_row_stops_being_a_seed(self):
        row = {'state': 'preseeded_from_channels', 'status': 'live'}
        self.assertTrue(S.take_preseed_marker(row))
        self.assertNotIn('state', row)

    def test_an_unfed_seed_keeps_its_marker(self):
        row = {'state': 'preseeded_from_channels', 'status': 'not_started'}
        self.assertFalse(S.take_preseed_marker(row))
        self.assertEqual('preseeded_from_channels', row['state'])

    def test_another_state_is_left_alone(self):
        row = {'state': 'two_source_agree', 'status': 'finished', 'score_home': 1, 'score_away': 0}
        self.assertFalse(S.take_preseed_marker(row))
        self.assertEqual('two_source_agree', row['state'])

    def test_the_sweep_clears_published_rows_this_run_never_carried(self):
        live = {'rows': [{'state': 'preseeded_from_channels', 'status': 'finished', 'score_home': 0, 'score_away': 0},
                         {'state': 'preseeded_from_channels', 'status': 'not_started'}]}
        self.assertEqual(1, S.sweep_preseed(live))
        self.assertEqual('preseeded_from_channels', live['rows'][1]['state'])


class BackfillTest(unittest.TestCase):

    def test_a_null_field_takes_the_source_its_block_already_names(self):
        live = {'rows': [{'match_key': 'a', 'score_source': None,
                          'score': {'home': 1, 'away': 0, 'source': 'live-lane/365scores'}}]}
        self.assertEqual((1, 0), S.backfill_score_source(live))
        self.assertEqual('live-lane/365scores', live['rows'][0]['score_source'])

    def test_a_score_whose_block_names_nothing_is_counted_not_invented(self):
        live = {'rows': [{'match_key': 'b', 'score': {'home': 1, 'away': 0, 'source': ''}}]}
        self.assertEqual((0, 1), S.backfill_score_source(live))
        self.assertIsNone(live['rows'][0].get('score_source'))

    def test_a_row_with_no_score_is_left_alone(self):
        live = {'rows': [{'match_key': 'c', 'score': {'home': None, 'away': None, 'source': ''}}]}
        self.assertEqual((0, 0), S.backfill_score_source(live))


class ScoreSourceGuardTest(unittest.TestCase):
    """2026-12-17 (parent 20:43 EET): the guard stops a number with no page behind it, not a name it does not know.

    Measured on the live lane: 2026-12-16|20:00|ys:9875|ys:8535 was refused for naming `livescore_tr` - a real
    source - while the row's actual defect was that it carried a score and no page to check it on. The name list is
    now a record that is reported; the page is the rule.
    """

    PAGE = 'https://www.ysscores.com/ar/match/1/x-vs-y'

    def _live(self, *rows):
        return {'rows': list(rows)}

    def test_a_live_lane_score_with_no_source_fails(self):
        live = self._live({'match_key': 'a', 'score': {'home': 1, 'away': 0, 'source': 'live-lane/365scores'},
                           'score_read_url': self.PAGE})
        own, other, unknown, unpaged = S.score_source_guard(live)
        self.assertEqual(['a'], own)
        self.assertEqual(0, other)
        self.assertEqual([], unknown)
        self.assertEqual([], unpaged)

    def test_a_declared_lane_is_counted_not_failed(self):
        live = self._live({'match_key': 'b', 'score': {'home': 1, 'away': 0, 'source': 'filgoal'},
                           'score_read_url': self.PAGE})
        own, other, unknown, unpaged = S.score_source_guard(live)
        self.assertEqual([], own)
        self.assertEqual(1, other)
        self.assertEqual([], unknown)
        self.assertEqual([], unpaged)

    def test_livescore_tr_is_a_declared_lane(self):
        self.assertIn('livescore_tr', S.KNOWN_LANES)
        live = self._live({'match_key': 'b2', 'score': {'home': 1, 'away': 1, 'source': 'livescore_tr'},
                           'score_read_url': self.PAGE})
        self.assertEqual(([], 1, [], []), S.score_source_guard(live))

    def test_a_source_nobody_declared_is_reported_and_does_not_fail(self):
        live = self._live({'match_key': 'c', 'score': {'home': 1, 'away': 0, 'source': 'some-blog'},
                           'score_read_url': self.PAGE})
        own, other, unknown, unpaged = S.score_source_guard(live)
        self.assertEqual([], own)
        self.assertEqual(0, other)
        self.assertEqual([('c', 'some-blog')], unknown, 'a name is reported, and it is not a verdict')
        self.assertEqual([], unpaged)

    def test_a_score_with_no_source_anywhere_is_reported(self):
        live = self._live({'match_key': 'd', 'score': {'home': 1, 'away': 0}, 'score_read_url': self.PAGE})
        self.assertEqual([('d', 'no source named')], S.score_source_guard(live)[2])

    def test_a_score_with_no_page_fails(self):
        live = self._live({'match_key': 'd2', 'score': {'home': 1, 'away': 0, 'source': 'filgoal'}})
        own, other, unknown, unpaged = S.score_source_guard(live)
        self.assertEqual(['d2'], unpaged, 'a number nobody can check is the defect')
        self.assertEqual([], own)

    def test_a_score_with_no_page_that_says_score_unproven_passes(self):
        live = self._live({'match_key': 'd3', 'score': {'home': 1, 'away': 0, 'source': 'livescore_tr'},
                           'score_unproven': 'no page was read for this score'})
        self.assertEqual(([], 1, [], []), S.score_source_guard(live))

    def test_a_named_source_passes(self):
        live = self._live({'match_key': 'e', 'score_source': 'live-lane/365scores',
                           'score': {'home': 2, 'away': 2, 'source': 'live-lane/365scores',
                                     'verified_url': self.PAGE}})
        self.assertEqual(([], 0, [], []), S.score_source_guard(live))

    def test_a_seeded_row_carrying_a_tick_score_fails(self):
        live = self._live({'match_key': 'f', 'state': 'preseeded_from_channels',
                           'score_source': 'live-lane/365scores',
                           'score': {'home': 0, 'away': 0, 'source': 'live-lane/365scores',
                                     'verified_url': self.PAGE}})
        self.assertEqual(['f'], S.score_source_guard(live)[0])

    def test_a_row_with_no_score_is_not_the_guards_business(self):
        live = self._live({'match_key': 'g', 'status': 'not_started', 'score': {'home': None, 'away': None}})
        self.assertEqual(([], 0, [], []), S.score_source_guard(live))

    def test_an_empty_file_is_clean(self):
        self.assertEqual(([], 0, [], []), S.score_source_guard({'rows': []}))


class TheBuildMarksAScoreWithNoPage(unittest.TestCase):

    def test_a_scored_row_with_no_page_gets_the_marker(self):
        live = {'rows': [{'match_key': 'a', 'score': {'home': 1, 'away': 0, 'source': 'livescore_tr'}}]}
        self.assertEqual(1, S.mark_unproven_scores(live))
        self.assertIn('no page', live['rows'][0]['score_unproven'])
        self.assertIs(False, live['rows'][0]['score_verified'])
        self.assertEqual(([], 1, [], []), S.score_source_guard(live), 'and then it passes the guard')

    def test_a_row_with_a_page_is_left_alone(self):
        live = {'rows': [{'match_key': 'b', 'score': {'home': 1, 'away': 0, 'source': 'filgoal'},
                          'score_read_url': 'https://example.invalid/p'}]}
        self.assertEqual(0, S.mark_unproven_scores(live))
        self.assertNotIn('score_unproven', live['rows'][0])

    def test_a_row_with_no_score_is_left_alone(self):
        live = {'rows': [{'match_key': 'c', 'score': {'home': None, 'away': None}}]}
        self.assertEqual(0, S.mark_unproven_scores(live))

if __name__ == '__main__':
    unittest.main()
