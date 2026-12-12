"""A row seeded from channels publishes no score, and the guard measures it on the file.

2026-12-12: 36 rows in match_live carried state=preseeded_from_channels and a score from live-lane/365scores -
Trabzon x Yabolonk printed 0-1 while the centre carried null. Clearing the marker alone would have left that number
looking ordinary, so the score goes with it, and any row that is not `sourced` must carry no score at all.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import score_source as S  # noqa: E402


def seeded(**kw):
    row = {'match_key': 'k', 'state': 'preseeded_from_channels', 'status': 'finished',
           'score': {'home': 0, 'away': 1, 'source': 'live-lane/365scores', 'verified_url': None}}
    row.update(kw)
    return row


class ASeededRowCarriesNoScore(unittest.TestCase):
    def test_clearing_the_marker_clears_the_score_too(self):
        row = seeded()
        self.assertTrue(S.take_preseed_marker(row))
        self.assertNotIn('state', row)
        self.assertIsNone(row['score']['home'])
        self.assertIsNone(row['score']['away'])
        self.assertIn('cleared', row['score'])

    def test_a_score_with_a_page_behind_it_survives(self):
        row = seeded(score={'home': 2, 'away': 0, 'verified_url': 'https://example/x'})
        self.assertTrue(S.take_preseed_marker(row))
        self.assertEqual(2, row['score']['home'])

    def test_a_row_that_was_never_seeded_is_not_touched(self):
        row = {'match_key': 'k', 'score': {'home': 1, 'away': 0}}
        self.assertFalse(S.take_preseed_marker(row))
        self.assertEqual(1, row['score']['home'])

    def test_the_guard_names_a_scored_row_that_is_not_sourced(self):
        live = {'rows': [{'match_key': 'a', 'score': {'home': 1, 'away': 0}, 'score_source_state': 'unverified'},
                         {'match_key': 'b', 'score': {'home': 1, 'away': 0}, 'score_source_state': 'sourced'},
                         {'match_key': 'c', 'score': {'home': None, 'away': None}}]}
        self.assertEqual(['a'], S.scores_without_a_read(live))

    def test_the_guard_is_silent_on_a_clean_file(self):
        live = {'rows': [{'match_key': 'b', 'score': {'home': 1, 'away': 0}, 'score_source_state': 'sourced'}]}
        self.assertEqual([], S.scores_without_a_read(live))


if __name__ == '__main__':
    unittest.main()
