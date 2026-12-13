#!/usr/bin/env python3
"""Which run keeps the build: the oldest one in progress, and nobody else.

2026-12-13 (parent): the dispatcher fires every five minutes and the build is longer, so every run used to be
cancelled by the next one. The gate now asks this before it does any work.
"""
import importlib.util
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
_spec = importlib.util.spec_from_file_location('one_build', os.path.join(ROOT, 'scripts',
                                                                        'one_build_at_a_time.py'))
O = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(O)


def run(i, at, status='in_progress'):
    return {'id': i, 'created_at': at, 'status': status}


class TheOldestRunKeepsTheBuild(unittest.TestCase):
    def test_an_older_run_in_progress_stops_this_one(self):
        me = run(20, '2026-12-13T15:20:00Z')
        others = {'workflow_runs': [run(10, '2026-12-13T15:15:00Z'), me]}
        self.assertEqual(O.older_run(me, others)['id'], 10)

    def test_the_oldest_run_itself_builds(self):
        me = run(10, '2026-12-13T15:15:00Z')
        others = {'workflow_runs': [me, run(20, '2026-12-13T15:20:00Z')]}
        self.assertIsNone(O.older_run(me, others))

    def test_a_queued_run_is_not_an_older_run(self):
        me = run(20, '2026-12-13T15:20:00Z')
        others = {'workflow_runs': [run(10, '2026-12-13T15:15:00Z', 'queued'), me]}
        self.assertIsNone(O.older_run(me, others))

    def test_a_tie_on_the_clock_goes_to_the_smaller_id(self):
        me = run(20, '2026-12-13T15:20:00Z')
        others = {'workflow_runs': [me, run(10, '2026-12-13T15:20:00Z')]}
        self.assertEqual(O.older_run(me, others)['id'], 10)

    def test_an_unreadable_list_is_not_a_reason_to_stop_the_lane(self):
        self.assertEqual(O.main(['/nonexistent-a.json', '/nonexistent-b.json']), 0)


if __name__ == '__main__':
    unittest.main()
