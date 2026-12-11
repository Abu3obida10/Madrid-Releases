"""A counter that cannot say what it counted out of is not a counter.

Eight metrics in live_ticks.json carried a count and no denominator, so the regression comparison borrowed the file's
record count and reported `0.0% -> 0.0%` about a comparison that never ran. Two of the eight were not even defects:
`in_play_rows` is however many fixtures are being played, and `finished_without_clock` is the normal state of a
finished row because the minute is stripped at FT by design. A population in a list of defect counts makes the number
move for a reason that is not a defect.

So each one answers the same question - what is the population that could carry this defect? - and either names it or
leaves the list:

  in_play_without_clock  count of rows in play with no clock      / rows in play
  finished_with_clock    count of finished rows still carrying one / rows that finished
  finished_but_not_over  count whose text disagrees with its status / rows whose status says finished
  disputed_score_published  count published as finished, disputed  / rows whose status says finished
  stale_flag_lies        count that say stale: false and are wrong / rows that carry the claim at all
  live_score_vs_centre   count that disagree or cannot be checked  / rows the comparison ran on

`in_play_rows` and `finished_without_clock` leave the list and are printed with the run, named, with the reason. A
removal that says nothing is a silent deletion; this one is a decision with a number attached.

One thing this patch does not do: move the reference. The baseline was accepted before these denominators existed, so
until a deliberate rebaseline writes them the comparison says `not_measured` - which is the truth, and better than the
borrowed denominator it used to print.
"""
import json
import os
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


def res():
    return {'status': 'ok', 'errors': [], 'warnings': [], 'metrics': {}, 'records': 0}


class TheClockCountersNameTheirPopulation(unittest.TestCase):

    def setUp(self):
        self.rows = [
            ('k1', {'status': '2H', 'minute': 63}),           # in play, clocked
            ('k2', {'status': '1H', 'minute': None}),         # in play, no clock - the defect
            ('k3', {'status': 'FT', 'minute': 90}),           # finished, clock not stripped
            ('k4', {'status': 'FT', 'minute': None}),
            ('k5', {'status': 'FT', 'minute': None}),
        ]

    def test_in_play_counts_the_broken_rows_out_of_the_rows_in_play(self):
        r = res()
        V.check_in_play_clock(r, self.rows, SPEC)
        self.assertEqual({'count': 1, 'total': 2}, r['metrics']['in_play_without_clock'])

    def test_finished_with_clock_counts_out_of_the_rows_that_finished(self):
        r = res()
        V.check_in_play_clock(r, self.rows, SPEC)
        self.assertEqual({'count': 1, 'total': 3}, r['metrics']['finished_with_clock'])

    def test_the_two_populations_left_the_metric_list(self):
        r = res()
        V.check_in_play_clock(r, self.rows, SPEC)
        for gone in ('in_play_rows', 'in_play_with_clock', 'finished_without_clock'):
            self.assertNotIn(gone, r['metrics'])

    def test_the_populations_are_printed_with_their_reason(self):
        r = res()
        V.check_in_play_clock(r, self.rows, SPEC)
        got = [x for x in r.get('reports') or [] if x['check'] == 'population_not_metric']
        self.assertEqual(1, len(got))
        self.assertIn('in_play_rows', got[0]['detail'])
        self.assertIn('finished_without_clock', got[0]['detail'])
        self.assertIn('populations', got[0]['detail'])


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


class EveryLiveTicksMetricHasADenominator(unittest.TestCase):

    def test_the_served_file_leaves_no_metric_without_one(self):
        """The invariant, read off the file the app is served: no metric, no denominator, no exception."""
        import tempfile
        tmp = tempfile.mkdtemp()
        for name in ('live_ticks.json', 'match_center.json'):
            src = os.path.join(ROOT, name)
            if os.path.exists(src):
                with open(src, encoding='utf-8') as fh:
                    doc = json.load(fh)
                with open(os.path.join(tmp, name), 'w', encoding='utf-8') as fh:
                    json.dump(doc, fh)
        import contextlib
        import io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            V.main(['--dir', tmp, '--health', os.path.join(tmp, 'health', 'health.json'),
                    '--baseline', os.path.join(tmp, 'health', 'baseline.json'),
                    '--history', os.path.join(tmp, 'health', 'history.json'), '--no-http'])
        with open(os.path.join(tmp, 'health', 'health.json'), encoding='utf-8') as fh:
            health = json.load(fh)
        metrics = ((health.get('files') or {}).get('live_ticks.json') or {}).get('metrics') or {}
        self.assertTrue(metrics, 'live_ticks wrote no metrics at all')
        without = sorted(m for m, v in metrics.items() if not isinstance(v, dict) or v.get('total') is None)
        self.assertEqual([], without, 'metrics with no denominator: %s' % without)


if __name__ == '__main__':
    unittest.main()
