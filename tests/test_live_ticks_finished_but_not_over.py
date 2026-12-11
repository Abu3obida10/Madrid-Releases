"""FT beside a status text that says the match did not end: blocking while the row is live, reported once it is old.

Owner 2026-12-09 (parent 13:41 and 15:51): live_ticks published two suspended matches as FT with the score they had
when play stopped (0-1 and 1-1; the centre has 2-1 and 3-2). The honest POSTPONED row beside them must not be named.
The severity is the row's age: a row live now stops a publish, a row from three days ago is reported.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
from feed_gate import validate_feeds as V  # noqa: E402

FILE_TIME = '2026-12-09T12:00:00Z'


def run(rows, generated=FILE_TIME):
    res = {'errors': [], 'warnings': [], 'fields': {}, 'metrics': {}, 'status': 'ok'}
    ctx = {'doc': {'generated_utc': generated}, 'now': V.parse_iso(generated)}
    V.check_finished_but_not_over(res, rows, V.SPECS['live_ticks.json'], ctx)
    return res


class FinishedButNotOver(unittest.TestCase):
    def test_a_live_row_is_named_and_blocks(self):
        res = run([('a', {'status': 'FT', 'status_text': 'Suspended',
                          'minute_at': '2026-12-09T11:30:00Z'}),
                   ('b', {'status': 'FT', 'status_text': 'Ended', 'minute_at': '2026-12-09T11:30:00Z'})])
        self.assertEqual(len(res['errors']), 1)
        e = res['errors'][0]
        self.assertEqual((e['check'], e['count'], e['sample']), ('finished_but_not_over', 1, ['a']))
        self.assertTrue(e['blocking'])
        # 2026-12-11 (parent): `total` is the denominator - the finished rows this counter can fire on, here both
        # rows, one of them live. A count with no population beside it is the defect the denominator rule closed.
        self.assertEqual(res['metrics']['finished_but_not_over'],
                         {'count': 1, 'total': 2, 'live': 1, 'history': 0, 'no_age': 0})

    def test_the_same_row_three_days_old_is_reported_not_blocking(self):
        res = run([('a', {'status': 'FT', 'status_text': 'Suspended',
                          'minute_at': '2026-12-06T12:30:32.825Z'})])
        e = res['errors'][0]
        self.assertEqual(e['check'], 'finished_but_not_over')
        self.assertFalse(e['blocking'])
        self.assertIn('reported, not blocking', e['detail'])

    def test_the_window_is_six_hours_of_the_rows_own_clock(self):
        inside = run([('a', {'status': 'FT', 'status_text': 'Suspended', 'minute_at': '2026-12-09T06:30:00Z'})])
        outside = run([('a', {'status': 'FT', 'status_text': 'Suspended', 'minute_at': '2026-12-09T05:30:00Z'})])
        self.assertTrue(inside['errors'][0]['blocking'])
        self.assertFalse(outside['errors'][0]['blocking'])

    def test_a_row_with_no_clock_is_reported_not_silent(self):
        res = run([('a', {'status': 'FT', 'status_text': 'Suspended'})])
        self.assertFalse(res['errors'][0]['blocking'])
        self.assertEqual(res['metrics']['finished_but_not_over']['no_age'], 1)

    def test_an_honest_postponed_row_is_not_named(self):
        res = run([('p', {'status': 'POSTPONED', 'status_text': 'Postponed', 'minute_at': '2026-12-09T11:30:00Z'}),
                   ('d', {'status': 'delayed', 'status_text': 'Delayed', 'minute_at': '2026-12-09T11:30:00Z'})])
        self.assertEqual(res['errors'], [])

    def test_every_ended_text_the_lane_writes_passes(self):
        rows = [(str(i), {'status': 'FT', 'status_text': t, 'minute_at': '2026-12-09T11:30:00Z'}) for i, t in enumerate(
            ['Ended', 'Just Ended', 'After ET', 'After Penalties', 'انتهت', 'انتهت للتو', None])]
        self.assertEqual(run(rows)['errors'], [])

    def test_the_count_is_in_the_metrics_even_at_zero(self):
        self.assertEqual(run([])['metrics']['finished_but_not_over'],
                         {'count': 0, 'total': 0, 'live': 0, 'history': 0, 'no_age': 0})

    def test_the_name_is_classified_and_the_entry_carries_the_severity(self):
        self.assertIn('finished_but_not_over', V.REPORTING_CHECKS)
        self.assertNotIn('finished_but_not_over', V.FAILING_CHECKS)
        self.assertNotIn('finished_but_not_over', V.BLOCKING_CHECKS)

    def test_a_blocking_entry_stops_a_publish_and_a_reporting_one_does_not(self):
        results = {'live_ticks.json': run([('a', {'status': 'FT', 'status_text': 'Suspended',
                                                  'minute_at': '2026-12-09T11:30:00Z'})])}
        self.assertEqual(V.gate_verdict(results, [])['blocking'], 1)
        results = {'live_ticks.json': run([('a', {'status': 'FT', 'status_text': 'Suspended',
                                                  'minute_at': '2026-12-06T12:30:00Z'})])}
        verdict = V.gate_verdict(results, [])
        self.assertEqual((verdict['ok'], verdict['blocking'], verdict['reporting']), (True, 0, 1))


if __name__ == '__main__':
    unittest.main()
