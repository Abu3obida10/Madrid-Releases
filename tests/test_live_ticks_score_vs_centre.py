"""A live_ticks score that disagrees with the centre: blocking while the row is live, reported once it is old.

Owner 2026-12-09 (parent 15:51): two rows were published 0-1 and 1-1 while the centre had 2-1 and 3-2, and no check
compared the two files, so the wrong score passed the whole gate. This is that comparison.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
from feed_gate import validate_feeds as V  # noqa: E402

FILE_TIME = '2026-12-09T12:00:00Z'
LIVE = '2026-12-09T11:30:00Z'
OLD = '2026-12-06T12:30:32.825Z'


def run(rows, centre, generated=FILE_TIME):
    res = {'errors': [], 'warnings': [], 'fields': {}, 'metrics': {}, 'status': 'ok'}
    ctx = {'doc': {'generated_utc': generated}, 'now': V.parse_iso(generated), 'centre_by_key': centre}
    V.check_live_score_vs_centre(res, rows, V.SPECS['live_ticks.json'], ctx)
    return res


def centre_row(home, away, verified=True):
    sc = {'home': home, 'away': away, 'source': 'ysscores' if verified else 'live-lane/unstated'}
    if verified:
        sc['verified_url'] = 'https://www.ysscores.com/ar/match/1/x'
    return {'match_key': 'k', 'score': sc}


class LiveScoreVsCentre(unittest.TestCase):
    def test_a_live_disagreement_blocks_and_prints_both_scores(self):
        res = run([('k', {'home_goals': 0, 'away_goals': 1, 'minute_at': LIVE})], {'k': centre_row(2, 1)})
        e = res['errors'][0]
        self.assertEqual((e['check'], e['count']), ('live_score_not_centre_score', 1))
        self.assertTrue(e['blocking'])
        self.assertIn('live 0-1, centre 2-1', e['detail'])

    def test_an_old_disagreement_is_reported(self):
        res = run([('k', {'home_goals': 1, 'away_goals': 1, 'minute_at': OLD})], {'k': centre_row(3, 2)})
        e = res['errors'][0]
        self.assertFalse(e['blocking'])
        self.assertIn('live 1-1, centre 3-2', e['detail'])

    def test_an_agreeing_row_is_silent_and_counted_as_compared(self):
        res = run([('k', {'home_goals': 2, 'away_goals': 1, 'minute_at': LIVE})], {'k': centre_row(2, 1)})
        self.assertEqual(res['errors'], [])
        self.assertEqual(res['metrics']['live_score_vs_centre']['compared'], 1)

    def test_a_row_with_no_integer_score_is_counted_as_not_compared(self):
        res = run([('k', {'home_goals': None, 'away_goals': None, 'minute_at': LIVE})], {'k': centre_row(2, 1)})
        self.assertEqual(res['metrics']['live_score_vs_centre']['not_compared'], 1)
        self.assertEqual(res['errors'], [])

    def test_a_centre_that_could_not_be_read_says_so_instead_of_passing(self):
        res = run([('k', {'home_goals': 0, 'away_goals': 1, 'minute_at': LIVE})], {})
        self.assertEqual([w['check'] for w in res['warnings']], ['live_score_not_compared'])
        self.assertEqual(res['errors'], [])

    def test_the_window_decides_the_severity(self):
        live = run([('k', {'home_goals': 0, 'away_goals': 0, 'minute_at': LIVE})], {'k': centre_row(1, 0)})
        old = run([('k', {'home_goals': 0, 'away_goals': 0, 'minute_at': '2026-12-09T05:00:00Z'})],
                  {'k': centre_row(1, 0)})
        self.assertTrue(live['errors'][0]['blocking'])
        self.assertFalse(old['errors'][0]['blocking'])

    def test_a_centre_with_no_verified_read_is_not_called_right_or_wrong(self):
        res = run([('k', {'home_goals': 3, 'away_goals': 2, 'minute_at': LIVE})], {'k': centre_row(1, 1, verified=False)})
        self.assertEqual([e['check'] for e in res['errors']], ['live_score_centre_unverified'])
        self.assertFalse(res['errors'][0]['blocking'])
        self.assertIn('centre source live-lane/unstated', res['errors'][0]['detail'])
        self.assertEqual(res['metrics']['live_score_vs_centre']['centre_unverified'], 1)

    def test_a_verified_centre_names_the_live_row_as_the_defect(self):
        res = run([('k', {'home_goals': 3, 'away_goals': 2, 'minute_at': LIVE})], {'k': centre_row(1, 1)})
        self.assertEqual([e['check'] for e in res['errors']], ['live_score_not_centre_score'])
        self.assertTrue(res['errors'][0]['blocking'])

    def test_the_names_are_classified(self):
        for name in ('live_score_not_centre_score', 'live_score_not_compared', 'live_score_centre_unverified'):
            self.assertIn(name, V.REPORTING_CHECKS)


if __name__ == '__main__':
    unittest.main()
