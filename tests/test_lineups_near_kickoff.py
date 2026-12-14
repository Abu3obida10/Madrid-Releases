"""The lineup lane only works when a fixture is close to kickoff, and stays quiet when none is.

Owner 2026-12-07 (parent): an XI lands 44-49 minutes before kickoff, and the details lane fires about every 75
minutes, so the day shard was being rebuilt after the match had started or not at all. This is the gate in front
of the new 15-minute lane: the fixtures inside three hours of kickoff, or nothing and a single line. A gate that
quietly kept working would turn a cheap lane into a rebuild every quarter of an hour.
"""
import datetime as dt
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPT = os.path.join(ROOT, 'scripts', 'lineups_near_kickoff.py')

_spec = importlib.util.spec_from_file_location('lineups_near_kickoff', SCRIPT)
nk = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(nk)

NOW = dt.datetime(2026, 12, 7, 12, 0, 0)


def row(key, kickoff, status='not_started'):
    return {'match_key': key, 'kickoff_utc': kickoff, 'status': status}


class WhichFixturesAreNear(unittest.TestCase):
    def test_a_fixture_two_hours_away_is_in_and_one_five_hours_away_is_not(self):
        rows = [row('near', '2026-12-07T14:00:00Z'), row('far', '2026-12-07T17:00:00Z')]
        keys = [k for _w, k, _d in nk.near_kickoff(rows, NOW, 3)]
        self.assertEqual(keys, ['near'])

    def test_a_fixture_that_kicked_off_two_hours_ago_is_still_in(self):
        rows = [row('live', '2026-12-07T10:00:00Z', status='live')]
        self.assertEqual([k for _w, k, _d in nk.near_kickoff(rows, NOW, 3)], ['live'])

    def test_a_finished_fixture_four_hours_ago_is_out(self):
        rows = [row('done', '2026-12-07T08:00:00Z', status='finished')]
        self.assertEqual(nk.near_kickoff(rows, NOW, 3), [])

    def test_a_postponed_fixture_an_hour_away_is_out(self):
        rows = [row('postponed', '2026-12-07T13:00:00Z', status='postponed')]
        self.assertEqual(nk.near_kickoff(rows, NOW, 3), [])

    def test_a_fixture_with_no_announced_kickoff_is_out(self):
        rows = [{'match_key': 'unknown', 'kickoff_utc': None, 'status': 'not_started'},
                {'match_key': 'held', 'status': 'postponed', 'kickoff_time_unknown': True}]
        self.assertEqual(nk.near_kickoff(rows, NOW, 3), [])

    def test_the_soonest_fixture_comes_first(self):
        rows = [row('later', '2026-12-07T14:30:00Z'), row('sooner', '2026-12-07T12:40:00Z')]
        self.assertEqual([k for _w, k, _d in nk.near_kickoff(rows, NOW, 3)], ['sooner', 'later'])


class TheCommandLineStaysQuietWhenNothingIsNear(unittest.TestCase):
    def _run(self, rows, *extra):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        center = os.path.join(tmp, 'match_center.json')
        keys = os.path.join(tmp, 'near.txt')
        out = os.path.join(tmp, 'gh_out.txt')
        json.dump({'matches': rows}, open(center, 'w', encoding='utf-8'))
        r = subprocess.run([sys.executable, SCRIPT, '--now', '2026-12-07T12:00:00Z', '--center', center,
                            '--keys', keys, '--github-output', out] + list(extra),
                           capture_output=True, text=True)
        return r, keys, out

    def test_no_fixture_near_kickoff_exits_zero_with_an_empty_key_list(self):
        r, keys, out = self._run([row('far', '2026-12-07T20:00:00Z')])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('count=0', r.stdout)
        self.assertEqual(open(keys, encoding='utf-8').read(), '', 'a quiet fire still wrote keys')
        self.assertIn('count=0', open(out, encoding='utf-8').read())

    def test_the_keys_are_written_for_the_workflow_to_read(self):
        r, keys, out = self._run([row('a', '2026-12-07T13:00:00Z'), row('b', '2026-12-07T14:00:00Z')])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(open(keys, encoding='utf-8').read().split(), ['a', 'b'])
        self.assertIn('count=2', open(out, encoding='utf-8').read())

    def test_a_run_that_dies_before_counting_leaves_the_gate_closed(self):
        # the workflow opens the lane on `steps.gate.outputs.count != '0'`, and an output that was never written is
        # the empty string, which is not '0'. A run that dies has to leave 0 behind, not nothing.
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        out = os.path.join(tmp, 'gh_out.txt')
        r = subprocess.run([sys.executable, SCRIPT, '--now', '2026-12-07T12:00:00Z',
                            '--center', os.path.join(tmp, 'missing.json'),
                            '--keys', os.path.join(tmp, 'near.txt'), '--github-output', out],
                           capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0, 'a missing centre has to fail the step')
        self.assertEqual(open(out, encoding='utf-8').read().strip(), 'count=0',
                         'the gate reads != 0, and an empty output is not 0: a dying run must close it')

    def test_the_real_count_is_the_last_thing_written(self):
        r, _keys, out = self._run([row('a', '2026-12-07T13:00:00Z')])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(open(out, encoding='utf-8').read().split(), ['count=0', 'count=1'],
                         'GitHub takes the last value; the zero is the floor, not the answer')

    def test_the_cap_bounds_how_many_pages_one_fire_reads(self):
        rows = [row('k%d' % i, '2026-12-07T12:%02d:00Z' % i) for i in range(1, 6)]
        r, keys, _out = self._run(rows, '--max', '2')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len(open(keys, encoding='utf-8').read().split()), 2)


class TheLogSaysHowManyTheCapThrewAway(unittest.TestCase):
    """2026-12-12 (parent): the cap was applied before anything was counted, so the log printed the size of the
    queue and called it the size of the window. The one number that explains a fixture near kickoff nobody read -
    how many were inside the window and cut - was never printed at all. Three numbers every fire, and the count
    the lane opens on stays the size of the queue, not the size of the window.
    """

    def _run(self, rows, *extra):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        center = os.path.join(tmp, 'match_center.json')
        keys = os.path.join(tmp, 'near.txt')
        out = os.path.join(tmp, 'gh_out.txt')
        json.dump({'matches': rows}, open(center, 'w', encoding='utf-8'))
        r = subprocess.run([sys.executable, SCRIPT, '--now', '2026-12-07T12:00:00Z', '--center', center,
                            '--keys', keys, '--github-output', out] + list(extra),
                           capture_output=True, text=True)
        return r, keys, out

    def _five_inside(self):
        return [row('k%d' % i, '2026-12-07T12:%02d:00Z' % i) for i in range(1, 6)]

    def test_the_window_the_queue_and_the_cut_are_all_printed(self):
        r, _keys, _out = self._run(self._five_inside(), '--max', '2')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('5 inside, 2 in the queue (cap 2), 3 cut by the cap', r.stdout,
                      'the log has to separate the window from the queue, or a cut fixture is invisible')

    def test_a_window_that_fits_under_the_cap_says_it_cut_nothing(self):
        r, _keys, _out = self._run(self._five_inside(), '--max', '12')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('5 inside, 5 in the queue (cap 12), 0 cut by the cap', r.stdout)

    def test_the_count_the_lane_opens_on_is_the_queue_not_the_window(self):
        r, keys, out = self._run(self._five_inside(), '--max', '2')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(open(out, encoding='utf-8').read().split(), ['count=0', 'count=2'],
                         'the lane reads what it will read, so the count is the queue size')
        self.assertEqual(len(open(keys, encoding='utf-8').read().split()), 2)

    def test_the_cut_ones_are_the_farthest_from_now(self):
        r, keys, _out = self._run(self._five_inside(), '--max', '2')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(open(keys, encoding='utf-8').read().split(), ['k1', 'k2'],
                         'a cap that keeps the farthest fixture is a cap that misses the next kickoff')


class TheServedCentreIsWhatTheGateReads(unittest.TestCase):
    def test_the_gate_reads_the_served_fixture_list_and_finds_its_kickoffs(self):
        rows = json.load(open(os.path.join(ROOT, 'match_center.json'), encoding='utf-8'))['matches']
        near = nk.near_kickoff(rows, NOW, 3)
        self.assertTrue(all(k for _w, k, _d in near), 'a selected fixture has no key')
        self.assertTrue(all(abs(d) <= dt.timedelta(hours=3) for _w, _k, d in near))


if __name__ == '__main__':
    unittest.main()
