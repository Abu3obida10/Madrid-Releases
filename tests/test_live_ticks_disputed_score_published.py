"""A finished row published with a score its own confidence block marks disputed.

Owner 2026-12-09 (parent 15:59): "ده مش تأخير، ده إعلان غلط عن علم." Aston Villa v PSG was published 3-2 with
`confidence: {"score": "disputed"}` and status_text "انتهت للتو" against a 1-1 five sources confirm.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
from feed_gate import validate_feeds as V  # noqa: E402

FILE_TIME = '2026-12-09T12:00:00Z'
LIVE = '2026-12-09T11:30:00Z'
OLD = '2026-12-08T21:51:21.614Z'


def run(rows, generated=FILE_TIME):
    res = {'errors': [], 'warnings': [], 'fields': {}, 'metrics': {}, 'status': 'ok'}
    ctx = {'doc': {'generated_utc': generated}, 'now': V.parse_iso(generated)}
    V.check_disputed_score_published(res, rows, V.SPECS['live_ticks.json'], ctx)
    return res


class DisputedScorePublished(unittest.TestCase):
    def test_a_live_finished_row_is_named_and_blocks(self):
        res = run([('a', {'status': 'FT', 'home_goals': 3, 'away_goals': 2, 'minute_at': LIVE,
                          'confidence': {'score': 'disputed'}})])
        e = res['errors'][0]
        self.assertEqual((e['check'], e['count'], e['sample']), ('disputed_score_published', 1, ['a']))
        self.assertTrue(e['blocking'])

    def test_the_same_row_a_day_old_is_reported_not_blocking(self):
        res = run([('a', {'status': 'FT', 'home_goals': 3, 'away_goals': 2, 'minute_at': OLD,
                          'confidence': {'score': 'disputed'}})])
        self.assertFalse(res['errors'][0]['blocking'])
        self.assertIn('reported, not blocking', res['errors'][0]['detail'])

    def test_a_single_source_score_is_silent(self):
        res = run([('a', {'status': 'FT', 'home_goals': 1, 'away_goals': 1, 'minute_at': LIVE,
                          'confidence': {'score': 'single'}})])
        self.assertEqual(res['errors'], [])
        self.assertEqual(res['metrics']['disputed_score_published']['count'], 0)

    def test_a_live_row_is_counted_but_not_named(self):
        res = run([('a', {'status': 'LIVE', 'minute': 60, 'minute_at': LIVE,
                          'confidence': {'score': 'disputed'}})])
        self.assertEqual(res['errors'], [])
        # the metrics block gained `named_disagreement` (feed_gate/validate_feeds.py,
        # owner 2026-12-09 00:16Z) - the rows this check leaves unnamed because the row itself shows the
        # disagreement with every source's number. A live row that names nothing is not one of them, so it reads 0
        # while `any_status` counts it: the two numbers answer different questions and both stay visible.
        # 2026-12-11 (parent): the metric carries its denominator, `total` - the rows this counter can fire on,
        # which is the finished ones. A live row is counted in `any_status` and is not part of that population, so
        # `total` is 0 here while `any_status` is 1: the two numbers answer different questions, and a counter that
        # cannot say what it counted out of is the defect `test_every_live_ticks_metric_has_a_denominator` closed.
        self.assertEqual(res['metrics']['disputed_score_published'],
                         {'count': 0, 'total': 0, 'live': 0, 'history': 0, 'no_age': 0, 'any_status': 1,
                          'named_disagreement': 0})

    def test_the_name_is_classified(self):
        self.assertIn('disputed_score_published', V.REPORTING_CHECKS)
        self.assertNotIn('disputed_score_published', V.BLOCKING_CHECKS)


if __name__ == '__main__':
    unittest.main()
