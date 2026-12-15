#!/usr/bin/env python3
"""A hung runner must not be able to hold the lane.

Owner 2026-12-15 (parent 23:31 Cairo): #3517 reported `in_progress` from 21:19:05Z with no update and held the
match-center concurrency group, so #3518 waited in `pending` behind it and the centre published nothing for the
evening. Two rules came out of it: an older run that has gone quiet does not stop the lane (one_build_at_a_time),
and a run that has gone quiet is cancelled (cancel_a_run_that_is_not_working).
"""
import datetime as dt
import importlib.util
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, 'scripts', name + '.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


O = load('one_build_at_a_time')
C = load('cancel_a_run_that_is_not_working')

NOW = dt.datetime(2026, 12, 15, 21, 35, tzinfo=dt.timezone.utc)


def run(i, created, updated=None, status='in_progress'):
    return {'id': i, 'run_number': i, 'created_at': created,
            'updated_at': updated if updated is not None else created, 'status': status}


class AnOlderRunThatIsWorkingStillKeepsTheBuild(unittest.TestCase):
    def test_a_fresh_older_run_blocks_this_one(self):
        me = run(20, '2026-12-15T21:30:00Z')
        others = {'workflow_runs': [run(10, '2026-12-15T21:20:00Z', '2026-12-15T21:33:00Z'), me]}
        self.assertEqual(O.older_run(me, others, now=NOW)['id'], 10)

    def test_the_oldest_run_itself_builds(self):
        me = run(10, '2026-12-15T21:20:00Z', '2026-12-15T21:33:00Z')
        others = {'workflow_runs': [me, run(20, '2026-12-15T21:30:00Z')]}
        self.assertIsNone(O.older_run(me, others, now=NOW))


class AnOlderRunThatWentQuietDoesNotStopTheLane(unittest.TestCase):
    def test_a_stale_older_run_does_not_block(self):
        me = run(20, '2026-12-15T21:26:33Z')
        others = {'workflow_runs': [run(10, '2026-12-15T21:18:35Z', '2026-12-15T21:19:05Z'), me]}
        self.assertIsNone(O.older_run(me, others, now=NOW))

    def test_the_stale_run_is_named_so_it_can_be_cancelled(self):
        me = run(20, '2026-12-15T21:26:33Z')
        others = {'workflow_runs': [run(10, '2026-12-15T21:18:35Z', '2026-12-15T21:19:05Z'), me]}
        stuck = O.stuck_older(me, others, now=NOW)
        self.assertEqual([r['id'] for r in stuck], [10])
        self.assertGreater(stuck[0]['age_min'], 10)

    def test_the_gate_builds_past_it_and_says_so_on_the_run_page(self):
        import json
        import shutil
        import tempfile
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        me = os.path.join(d, 'me.json')
        others = os.path.join(d, 'others.json')
        summary = os.path.join(d, 'summary.md')
        with open(me, 'w', encoding='utf-8') as fh:
            json.dump(run(20, '2026-12-15T21:26:33Z'), fh)
        with open(others, 'w', encoding='utf-8') as fh:
            json.dump({'workflow_runs': [run(10, '2026-12-15T21:18:35Z', '2026-12-15T21:19:05Z')]}, fh)
        self.assertEqual(O.main([me, others, '--summary', summary, '--stale-min', '10']), 0)
        with open(summary, encoding='utf-8') as fh:
            self.assertIn('has not said anything', fh.read())


class AQuietRunIsCancelled(unittest.TestCase):
    def test_the_hung_run_from_tonight_is_found(self):
        runs = {'workflow_runs': [run(49649845125, '2026-12-15T21:18:35Z', '2026-12-15T21:19:05Z')]}
        found = C.stuck(runs, now=NOW)
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]['run_number'], 49649845125)

    def test_a_working_run_is_left_alone(self):
        runs = {'workflow_runs': [run(2, '2026-12-15T21:30:00Z', '2026-12-15T21:33:00Z')]}
        self.assertEqual(C.stuck(runs, now=NOW), [])

    def test_a_queued_run_is_not_reaped(self):
        runs = {'workflow_runs': [run(3, '2026-12-15T21:00:00Z', '2026-12-15T21:00:00Z', status='queued')]}
        self.assertEqual(C.stuck(runs, now=NOW), [])

    def test_without_apply_nothing_is_cancelled(self):
        import json
        import shutil
        import tempfile
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        path = os.path.join(d, 'runs.json')
        with open(path, 'w', encoding='utf-8') as fh:
            json.dump({'workflow_runs': [run(49649845125, '2026-12-15T21:18:35Z', '2026-12-15T21:19:05Z')]}, fh)
        self.assertEqual(C.main([path]), 0)

    def test_apply_without_a_repo_cancels_nothing(self):
        import json
        import shutil
        import tempfile
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        path = os.path.join(d, 'runs.json')
        with open(path, 'w', encoding='utf-8') as fh:
            json.dump({'workflow_runs': [run(49649845125, '2026-12-15T21:18:35Z', '2026-12-15T21:19:05Z')]}, fh)
        self.assertEqual(C.main([path, '--apply']), 0)


if __name__ == '__main__':
    unittest.main()
