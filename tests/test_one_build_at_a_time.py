#!/usr/bin/env python3
"""Which run keeps the build: the oldest one in progress, and nobody else.

2026-12-13 (parent): the dispatcher fires every five minutes and the build is longer, so every run used to be
cancelled by the next one. The gate now asks this before it does any work.
"""
import importlib.util
import os
import shutil
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
_spec = importlib.util.spec_from_file_location('one_build', os.path.join(ROOT, 'scripts',
                                                                        'one_build_at_a_time.py'))
O = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(O)


NOW = __import__('datetime').datetime(2026, 12, 13, 15, 30, tzinfo=__import__('datetime').timezone.utc)


def run(i, at, status='in_progress', updated=None):
    """A run that is working: its last update is a minute before NOW unless a case says otherwise."""
    return {'id': i, 'created_at': at, 'updated_at': updated or '2026-12-13T15:29:00Z', 'status': status}


class TheOldestRunKeepsTheBuild(unittest.TestCase):
    def test_an_older_run_in_progress_stops_this_one(self):
        me = run(20, '2026-12-13T15:20:00Z')
        others = {'workflow_runs': [run(10, '2026-12-13T15:15:00Z'), me]}
        self.assertEqual(O.older_run(me, others, now=NOW)['id'], 10)

    def test_the_oldest_run_itself_builds(self):
        me = run(10, '2026-12-13T15:15:00Z')
        others = {'workflow_runs': [me, run(20, '2026-12-13T15:20:00Z')]}
        self.assertIsNone(O.older_run(me, others, now=NOW))

    def test_a_queued_run_is_not_an_older_run(self):
        me = run(20, '2026-12-13T15:20:00Z')
        others = {'workflow_runs': [run(10, '2026-12-13T15:15:00Z', 'queued'), me]}
        self.assertIsNone(O.older_run(me, others, now=NOW))

    def test_a_tie_on_the_clock_goes_to_the_smaller_id(self):
        me = run(20, '2026-12-13T15:20:00Z')
        others = {'workflow_runs': [me, run(10, '2026-12-13T15:20:00Z')]}
        self.assertEqual(O.older_run(me, others, now=NOW)['id'], 10)

    def test_an_unreadable_list_is_not_a_reason_to_stop_the_lane(self):
        self.assertEqual(O.main(['/nonexistent-a.json', '/nonexistent-b.json'], now=NOW), 0)


class TheRunPageSaysWhyNothingWasBuilt(unittest.TestCase):
    """2026-12-13 (parent): a skipped run's conclusion is `success`, so from the outside a run that built
    nothing looks exactly like a run that built. The verdict goes on the run page as well as in the log."""

    def setUp(self):
        import tempfile
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.me = os.path.join(self.dir, 'me.json')
        self.others = os.path.join(self.dir, 'others.json')
        self.summary = os.path.join(self.dir, 'summary.md')
        with open(self.me, 'w', encoding='utf-8') as fh:
            fh.write('{"id": 20, "created_at": "2026-12-13T15:20:00Z", "updated_at": "2026-12-13T15:29:00Z", '
                     '"status": "in_progress"}')

    def _others(self, *runs):
        import json
        with open(self.others, 'w', encoding='utf-8') as fh:
            json.dump({'workflow_runs': list(runs)}, fh)

    def _text(self):
        with open(self.summary, encoding='utf-8') as fh:
            return fh.read()

    def test_a_skipped_run_says_it_built_nothing_and_names_the_builder(self):
        self._others(run(10, '2026-12-13T15:15:00Z'))
        self.assertEqual(O.main([self.me, self.others, '--summary', self.summary, '--stale-min', '10'], now=NOW), 1)
        text = self._text()
        self.assertIn('leaves without building', text)
        self.assertIn('`10`', text)
        self.assertIn('built nothing', text)

    def test_a_building_run_says_so(self):
        self._others(run(30, '2026-12-13T15:25:00Z'))
        self.assertEqual(O.main([self.me, self.others, '--summary', self.summary, '--stale-min', '10'], now=NOW), 0)
        self.assertIn('builds', self._text())
        self.assertNotIn('leaves without building', self._text())

    def test_an_unreadable_list_says_it_built_anyway(self):
        self.assertEqual(O.main(['/nonexistent-a.json', '/nonexistent-b.json', '--summary', self.summary], now=NOW), 0)
        self.assertIn('could not be read', self._text())

    def test_a_summary_that_cannot_be_written_does_not_change_the_verdict(self):
        self._others(run(10, '2026-12-13T15:15:00Z'))
        self.assertEqual(O.main([self.me, self.others, '--summary', '/nonexistent-dir/summary.md', '--stale-min', '10'], now=NOW), 1)

    def test_no_summary_flag_still_returns_the_verdict(self):
        self._others(run(10, '2026-12-13T15:15:00Z'))
        self.assertEqual(O.main([self.me, self.others, '--stale-min', '10'], now=NOW), 1)


if __name__ == '__main__':
    unittest.main()
