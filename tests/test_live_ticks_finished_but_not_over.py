"""FT beside a status text that says the match did not end is a finding, row by row.

Owner 2026-12-09 (parent 13:41): live_ticks published two suspended matches as FT with the score they had when play
stopped (0-1 and 1-1; the centre has 2-1 and 3-2). The honest POSTPONED row beside them must not be named.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
from feed_gate import validate_feeds as V  # noqa: E402


def run(rows):
    res = {'errors': [], 'warnings': [], 'fields': {}, 'metrics': {}, 'status': 'ok'}
    V.check_finished_but_not_over(res, rows, V.SPECS['live_ticks.json'])
    return res


class FinishedButNotOver(unittest.TestCase):
    def test_ft_with_a_suspended_text_is_named(self):
        res = run([('a', {'status': 'FT', 'status_text': 'Suspended'}),
                   ('b', {'status': 'FT', 'status_text': 'Ended'})])
        self.assertEqual([(e['check'], e['count']) for e in res['errors']], [('finished_but_not_over', 1)])
        self.assertEqual(res['errors'][0]['sample'], ['a'])

    def test_an_honest_postponed_row_is_not_named(self):
        res = run([('p', {'status': 'POSTPONED', 'status_text': 'Postponed'}),
                   ('d', {'status': 'delayed', 'status_text': 'Delayed'})])
        self.assertEqual(res['errors'], [])

    def test_every_ended_text_the_lane_writes_passes(self):
        rows = [(str(i), {'status': 'FT', 'status_text': t}) for i, t in enumerate(
            ['Ended', 'Just Ended', 'After ET', 'After Penalties', 'انتهت', 'انتهت للتو', None])]
        self.assertEqual(run(rows)['errors'], [])

    def test_the_count_is_in_the_metrics_even_at_zero(self):
        self.assertEqual(run([])['metrics']['finished_but_not_over'], {'count': 0})

    def test_it_reports_it_does_not_block(self):
        self.assertIn('finished_but_not_over', V.REPORTING_CHECKS)
        self.assertNotIn('finished_but_not_over', V.FAILING_CHECKS)
        self.assertNotIn('finished_but_not_over', V.BLOCKING_CHECKS)


if __name__ == '__main__':
    unittest.main()
