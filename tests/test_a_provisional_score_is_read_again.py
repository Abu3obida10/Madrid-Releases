#!/usr/bin/env python3
"""A score read while the match was being played is not a result.

Owner 2026-12-17 (parent 19:39 Cairo): USA x Jamaica was published `finished 0-0` and the source carries 4-0. The
row's score came from the live lane at 20:53:41Z, twenty-three minutes after kickoff, and named no source
(`live-lane/unstated`). Two rules made it permanent: the backfill only reads a row with NO score, and the builder
never overwrites one. So a number read at minute 23 was the final answer for ever.

The line drawn here: a score the live lane wrote and no page proved is provisional and may be replaced by a page
read. A score a page proved is never touched, whatever it says.
"""
import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import backfill_scores as B
import build_match_center as C

NOW = dt.datetime(2026, 12, 17, 19, 0, tzinfo=dt.timezone.utc)


def row(score):
    return {'match_key': '2026-12-13|20:30|ys:6713|ys:5806', 'kickoff_utc': '2026-12-13T20:30:00Z',
            'status': 'finished', 'score': score, 'score_home': score.get('home'),
            'score_away': score.get('away'), 'competition_ar': 'مباراة ودية'}


LIVE = {'home': 0, 'away': 0, 'source': 'live-lane/unstated', 'as_of': '2026-12-13T20:53:41Z'}
PAGED = {'home': 4, 'away': 0, 'source': 'ysscores', 'as_of': '2026-12-13T22:40:00Z',
         'verified_url': 'https://www.ysscores.com/ar/match/6480823/x'}


class TheLiveLanesMidMatchScoreIsReadAgain(unittest.TestCase):
    def test_it_is_provisional(self):
        self.assertTrue(B.is_provisional_score(row(LIVE)))

    def test_a_score_a_page_proved_is_not(self):
        self.assertFalse(B.is_provisional_score(row(PAGED)))

    def test_a_row_with_no_score_is_not_called_provisional(self):
        self.assertFalse(B.is_provisional_score(row({})))

    def test_the_backfill_selects_it(self):
        cands, skipped = B.select([row(LIVE)], NOW)
        self.assertEqual([r['match_key'] for r in cands], ['2026-12-13|20:30|ys:6713|ys:5806'])
        self.assertEqual(skipped, [])

    def test_the_backfill_still_skips_a_page_proved_score(self):
        cands, skipped = B.select([row(PAGED)], NOW)
        self.assertEqual(cands, [])
        self.assertEqual([s['reason_code'] for s in skipped], ['already_has_a_score'])


class TheBuilderReplacesOnlyTheProvisionalOne(unittest.TestCase):
    def _sb(self):
        return {'home': 4, 'away': 0, 'source': 'ysscores', 'read_at_utc': '2026-12-17T19:00:00Z',
                'source_url': 'https://www.ysscores.com/ar/match/6480823/x', 'status': 'finished'}

    def test_the_provisional_score_is_replaced_and_the_old_one_kept_beside_it(self):
        rec = row(dict(LIVE))
        self.assertEqual(C.apply_score_backfill(rec, self._sb()), 1)
        self.assertEqual((rec['score_home'], rec['score_away']), (4, 0))
        self.assertEqual(rec['score']['source'], 'ysscores')
        self.assertEqual(rec['score_replaced']['home'], 0)
        self.assertEqual(rec['score_replaced']['source'], 'live-lane/unstated')

    def test_a_page_proved_score_is_left_alone(self):
        rec = row(dict(PAGED))
        self.assertEqual(C.apply_score_backfill(rec, self._sb()), 0)
        self.assertEqual((rec['score_home'], rec['score_away']), (4, 0))
        self.assertNotIn('score_replaced', rec)


if __name__ == '__main__':
    unittest.main()
