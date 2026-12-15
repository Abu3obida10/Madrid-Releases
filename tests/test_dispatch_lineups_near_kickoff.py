"""A lineups run is asked for only when a fixture kicks off soon, and the counters say what was decided.

Owner 2026-12-16 (parent 01:34 Cairo): the centre dispatches refresh-lineups when a not_started fixture kicks off
inside a 3-hour window, skips when there is none or when the lane is already in flight, and writes the counts to
health/lineups_dispatch.json.

The condition reads `kickoff_utc`: measured on origin/main at 2026-12-15T23:30Z, 436 of 436 not_started rows carry
`starts_at: null` and 434 carry `kickoff_utc`. A run that is QUEUED counts as in flight, because GitHub cancels a
pending run in the same concurrency group the moment a newer one is queued - that is how this lane lost its
workflow_run trigger on 2026-12-13.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import dispatch_lineups_near_kickoff as D  # noqa: E402

NOW = '2026-12-15T23:30:00Z'


def row(key, status='not_started', kickoff='2026-12-16T01:00:00Z', starts_at=None):
    return {'match_key': key, 'status': status, 'kickoff_utc': kickoff, 'starts_at': starts_at}


class TheWindow(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.centre = os.path.join(self.tmp, 'match_center.json')
        self.record = os.path.join(self.tmp, 'health', 'lineups_dispatch.json')
        self.posts = []
        self._get, self._post = D._get, D._post
        D._post = lambda url: (self.posts.append(url), (204, ''))[1]
        self.addCleanup(setattr, D, '_get', self._get)
        self.addCleanup(setattr, D, '_post', self._post)
        os.environ['GH_TOKEN'] = 'x'

    def centre_with(self, rows):
        with open(self.centre, 'w', encoding='utf-8') as f:
            json.dump({'matches': rows}, f)

    def lane(self, run_number=None, status='in_progress'):
        D._get = lambda url: {'workflow_runs': ([{'run_number': run_number, 'status': status}]
                                                if run_number else [])}

    def run_it(self):
        return D.main(['--centre', self.centre, '--record', self.record, '--now', NOW, '--write'])

    def read(self):
        with open(self.record, encoding='utf-8') as f:
            return json.load(f)

    def test_a_kickoff_inside_the_window_asks_for_the_lane(self):
        self.centre_with([row('k1', kickoff='2026-12-16T02:00:00Z'), row('k2', kickoff='2026-12-18T20:00:00Z')])
        self.lane()
        self.run_it()
        self.assertEqual(len(self.posts), 1)
        self.assertIn('refresh-lineups.yml/dispatches', self.posts[0])
        rec = self.read()
        self.assertEqual(rec['decision'], 'dispatched')
        self.assertEqual(rec['nearest_kickoff_utc'], '2026-12-16T02:00:00Z')
        self.assertEqual(rec['kickoffs_in_window'], 1)
        self.assertEqual(rec['counts'], {'dispatched': 1, 'skipped': 0})

    def test_no_kickoff_inside_the_window_is_a_skip_and_nothing_is_sent(self):
        self.centre_with([row('k1', kickoff='2026-12-16T06:00:00Z'), row('k2', status='finished')])
        self.lane()
        self.run_it()
        self.assertEqual(self.posts, [])
        rec = self.read()
        self.assertEqual(rec['decision'], 'skipped')
        self.assertEqual(rec['reason'], 'no_kickoff_in_window')
        self.assertEqual(rec['not_started'], 1)
        self.assertEqual(rec['counts'], {'dispatched': 0, 'skipped': 1})

    def test_a_lane_already_running_is_a_skip(self):
        self.centre_with([row('k1', kickoff='2026-12-16T01:00:00Z')])
        self.lane(run_number=88, status='in_progress')
        self.run_it()
        self.assertEqual(self.posts, [])
        rec = self.read()
        self.assertEqual(rec['reason'], 'lane_already_running')
        self.assertEqual(rec['run_in_flight'], 88)

    def test_a_queued_run_counts_as_in_flight(self):
        """A pending run in the same group is cancelled the moment a newer one queues - so it is in flight."""
        self.centre_with([row('k1', kickoff='2026-12-16T01:00:00Z')])
        D._get = lambda url: ({'workflow_runs': []} if 'in_progress' in url
                              else {'workflow_runs': [{'run_number': 91, 'status': 'queued'}]})
        self.run_it()
        self.assertEqual(self.posts, [], 'a queued run was dispatched over')
        self.assertEqual(self.read()['run_in_flight'], 91)

    def test_starts_at_is_not_the_clock(self):
        self.centre_with([row('k1', kickoff='2026-12-16T01:00:00Z', starts_at=None),
                          row('k2', kickoff=None, starts_at='2026-12-16T01:00:00Z')])
        self.lane()
        self.run_it()
        rec = self.read()
        self.assertEqual(rec['not_started'], 2)
        self.assertEqual(rec['kickoffs_in_window'], 1, 'the row whose only clock is starts_at was counted')

    def test_the_counters_add_up_across_runs(self):
        self.centre_with([row('k1', kickoff='2026-12-16T01:00:00Z')])
        self.lane()
        self.run_it()
        self.centre_with([row('k1', kickoff='2026-12-16T09:00:00Z')])
        self.run_it()
        self.assertEqual(self.read()['counts'], {'dispatched': 1, 'skipped': 1})

    def test_a_refused_dispatch_is_recorded_not_called_a_win(self):
        self.centre_with([row('k1', kickoff='2026-12-16T01:00:00Z')])
        self.lane()
        D._post = lambda url: (403, 'Resource not accessible')
        self.run_it()
        rec = self.read()
        self.assertEqual(rec['decision'], 'skipped')
        self.assertEqual(rec['reason'], 'dispatch_failed_http_403')
        self.assertEqual(rec['counts'], {'dispatched': 0, 'skipped': 1})


if __name__ == '__main__':
    unittest.main()
