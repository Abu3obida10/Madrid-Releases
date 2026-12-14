"""A counter that cannot say what it counted out of is not a counter - and a population is not a counter at all.

Eight metrics in live_ticks.json carried a count and no denominator, so the regression comparison borrowed the file's
record count and reported `0.0% -> 0.0%` about a comparison that never ran.

Two things had to be told apart, and the first shape of this change got the second one wrong:

  * a DEFECT counter needs the population that can carry it. In play with no clock, out of the rows in play.
  * a POPULATION counter has no defect to count. `in_play_rows` is however many fixtures are being played, and a
    finished row's clock - present or absent - is a fact about the strip rule, which removes the minute at FT by
    design since the worker of 2026-12-06T18:00Z. `finished_with_clock` counts the rows that finished before that
    rule existed (83 of 267 on the served file); it is history, and freezing 83 as a defect to track to zero would
    have accepted history as a bug.

Populations stay in `metrics` because another report reads them by name - `clock_field_out_of_play` prints all four -
and deleting them printed zeros where numbers used to be. They leave the COMPARISON instead, by name, in
POPULATION_COUNTERS, and one `population_not_metric` line per file prints their numbers with the reason.

So the invariant is: every metric is either a defect count with a denominator, or a named population that is not
compared. Nothing is silently compared against the file's record count any more.
"""
import json
import os
import shutil
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for p in (os.path.join(ROOT, 'scripts'), os.path.join(ROOT, 'scripts', 'feed_gate')):
    if p not in sys.path:
        sys.path.insert(0, p)

from feed_gate import validate_feeds as V  # noqa: E402

SPEC = {'in_play': ('1H', '2H', 'HT'), 'clock_field': 'minute',
        'finished_status': 'FT', 'not_finished_texts': ('abandoned', 'suspended'),
        'stale_field': 'stale', 'disputed_score_path': 'confidence.score',
        'disputed_score_values': ('disputed',)}

ROWS = [
    ('k1', {'status': '2H', 'minute': 63}),           # in play, clocked
    ('k2', {'status': '1H', 'minute': None}),         # in play, no clock - the defect
    ('k3', {'status': 'FT', 'minute': 90}),           # finished before the strip rule
    ('k4', {'status': 'FT', 'minute': None}),
    ('k5', {'status': 'FT', 'minute': None}),
]


def res():
    return {'status': 'ok', 'errors': [], 'warnings': [], 'metrics': {}, 'records': 0,
            'complete_ratio': 0.9, 'fields': {}, 'sets': {}}


def base(metrics):
    return {'coverage_rows': 0, 'complete_ratio': 0.9, 'metrics': metrics, 'fields': {}, 'sets': {}}


class TheClockCountersAreToldApart(unittest.TestCase):

    def setUp(self):
        self.r = res()
        V.check_in_play_clock(self.r, ROWS, SPEC)

    def test_the_defect_counter_counts_out_of_the_rows_in_play(self):
        self.assertEqual({'count': 1, 'total': 2}, self.r['metrics']['in_play_without_clock'])

    def test_the_populations_stay_in_the_file_for_the_report_that_reads_them(self):
        # clock_field_out_of_play prints all four by name; deleting them printed zeros.
        self.assertEqual(2, self.r['metrics']['in_play_rows']['count'])
        self.assertEqual(1, self.r['metrics']['in_play_with_clock']['count'])
        self.assertEqual(1, self.r['metrics']['finished_with_clock']['count'])
        self.assertEqual(2, self.r['metrics']['finished_without_clock']['count'])

    def test_a_population_carries_no_denominator_because_it_counts_no_defect(self):
        for name in ('in_play_rows', 'in_play_with_clock', 'finished_with_clock', 'finished_without_clock'):
            self.assertIsNone(self.r['metrics'][name].get('total'), name)

    def test_every_population_is_named_in_the_set_that_skips_the_comparison(self):
        for name in ('in_play_rows', 'in_play_with_clock', 'finished_with_clock', 'finished_without_clock'):
            self.assertIn(name, V.POPULATION_COUNTERS)
        self.assertNotIn('in_play_without_clock', V.POPULATION_COUNTERS)


class TheComparisonSkipsThemOutLoud(unittest.TestCase):

    def test_a_population_is_printed_and_not_compared(self):
        r = res()
        r['metrics'] = {'in_play_rows': {'count': 2}}
        out = V.check_regression(r, base({'in_play_rows': {'ratio': 0.0, 'count': 9}}), 0.03, 0.05, 5)
        self.assertEqual([], out['regressions'])
        got = [r for r in out['reports'] if r['check'] == 'population_not_metric']
        self.assertEqual(1, len(got))
        self.assertIn('in_play_rows', got[0]['detail'])
        self.assertIn('not compared', got[0]['detail'])

    def test_a_defect_counter_with_a_population_is_still_compared(self):
        out = V.check_regression(res(), base({'in_play_without_clock': {'ratio': 0.0, 'total': 2, 'count': 0}}),
                                 0.03, 0.05, 5)
        self.assertEqual([], [r['check'] for r in out['reports'] if r['check'] == 'population_not_metric'])


class TheOtherCountersNameTheirs(unittest.TestCase):

    def test_finished_but_not_over_counts_out_of_the_rows_that_say_finished(self):
        rows = [('k1', {'status': 'FT', 'status_text': 'Abandoned'}),
                ('k2', {'status': 'FT', 'status_text': 'Ended'}),
                ('k3', {'status': '1H', 'status_text': 'Abandoned'})]
        r = res()
        V.check_finished_but_not_over(r, rows, SPEC)
        m = r['metrics']['finished_but_not_over']
        self.assertEqual(1, m['count'])
        self.assertEqual(2, m['total'])

    def test_stale_flag_counts_out_of_the_rows_that_carry_the_claim(self):
        rows = [('k1', {'status': 'FT', 'status_text': 'Abandoned', 'stale': False}),
                ('k2', {'status': 'FT', 'status_text': 'Ended', 'stale': False}),
                ('k3', {'status': 'FT', 'status_text': 'Ended'})]
        r = res()
        V.check_stale_flag_honesty(r, rows, SPEC)
        m = r['metrics']['stale_flag_lies']
        self.assertEqual(1, m['count'])
        self.assertEqual(2, m['total'])


class EveryLiveTicksMetricIsOneOrTheOther(unittest.TestCase):

    def test_the_served_file_has_no_metric_that_is_neither(self):
        """Read off the file the app is served: every counter is a defect with a denominator, or a named population."""
        import contextlib
        import io
        import tempfile
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        for name in ('live_ticks.json', 'match_center.json'):
            src = os.path.join(ROOT, name)
            if os.path.exists(src):
                with open(src, encoding='utf-8') as fh:
                    doc = json.load(fh)
                with open(os.path.join(tmp, name), 'w', encoding='utf-8') as fh:
                    json.dump(doc, fh)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            V.main(['--dir', tmp, '--health', os.path.join(tmp, 'health', 'health.json'),
                    '--baseline', os.path.join(tmp, 'health', 'baseline.json'),
                    '--history', os.path.join(tmp, 'health', 'history.json'), '--no-http'])
        with open(os.path.join(tmp, 'health', 'health.json'), encoding='utf-8') as fh:
            health = json.load(fh)
        metrics = ((health.get('files') or {}).get('live_ticks.json') or {}).get('metrics') or {}
        self.assertTrue(metrics, 'live_ticks wrote no metrics at all')
        neither = sorted(m for m, v in metrics.items()
                         if m not in V.POPULATION_COUNTERS and (not isinstance(v, dict) or v.get('total') is None))
        self.assertEqual([], neither, 'counters that are neither a defect with a denominator nor a population: %s'
                         % neither)


if __name__ == '__main__':
    unittest.main()
