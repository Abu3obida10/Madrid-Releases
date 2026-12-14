#!/usr/bin/env python3
"""The events-cycle guard tells a quiet cycle from a hole, and names why rows were refused.

2026-12-13 (parent): the guard failed a run that built nothing. Run 49132885583 published 45 candidates, built
0, skipped 11 (0 for budget), and left 34 fresh - and the red line said only "no event row built
(candidates=45 skipped_budget=0)". Two defects behind that line: the builder computed a reason for every refused
row and published none of them, and the guard could not tell "nothing was due" (a quiet cycle, no failure) from
"rows were due and nothing came out" (the hole it exists for).
"""
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
_spec = importlib.util.spec_from_file_location(
    'check_match_events_cycle', os.path.join(ROOT, 'scripts', 'check_match_events_cycle.py'))
C = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(C)


def doc(**counts):
    base = dict(candidates=45, built_this_run=0, skipped_budget=0, skipped=11, fresh=34, due_by_age=7,
                skipped_reasons={'no final score in the centre: nothing to pin the game on': 8,
                                 'score moved: 365 (1, 0) vs centre (2, 0)': 3})
    base.update(counts)
    built = base['built_this_run']
    return {'counts': base, 'built': built, 'read_this_run': ['k%d' % i for i in range(built)]}


class AQuietCycleIsNotAFailure(unittest.TestCase):
    def test_nothing_due_and_nothing_built_passes(self):
        self.assertIsNone(C.check(doc(due_by_age=0, fresh=45, skipped=0, skipped_reasons={})))

    def test_due_rows_and_nothing_built_fails(self):
        err = C.check(doc())
        self.assertIsNotNone(err)
        self.assertIn('no event row built', err)

    def test_the_failure_names_why_the_rows_were_refused(self):
        err = C.check(doc())
        self.assertIn('while 7 row(s) were due', err)
        self.assertIn('no final score in the centre', err)
        self.assertIn('score moved', err)

    def test_a_file_that_does_not_publish_due_by_age_keeps_the_strict_verdict(self):
        # absence of the counter is not evidence that nothing was due
        d = doc()
        del d['counts']['due_by_age']
        err = C.check(d)
        self.assertIn('no event row built', err)
        self.assertIn('due_by_age not published', err)

    def test_a_cycle_that_built_a_row_passes(self):
        self.assertIsNone(C.check(doc(candidates=5, built_this_run=1, skipped_budget=0, due_by_age=1, fresh=4)))


class TheGuardStillFailsOnItsOwnFaults(unittest.TestCase):
    def test_missing_counters_fail(self):
        self.assertEqual(C.check({'counts': {}}), 'missing or invalid cycle counters')

    def test_a_negative_or_non_int_counter_fails(self):
        self.assertEqual(C.check(doc(candidates=-1)), 'missing or invalid cycle counters')
        self.assertEqual(C.check(doc(candidates='45')), 'missing or invalid cycle counters')

    def test_counters_that_disagree_with_the_rows_fail(self):
        d = doc(candidates=3, built_this_run=1, skipped_budget=3)
        self.assertEqual(C.check(d), 'cycle counters disagree with the rows this run read')

    def test_the_cli_exits_1_and_prints_the_error(self):
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        path = os.path.join(root, 'm.json')
        import json
        with open(path, 'w', encoding='utf-8') as fh:
            json.dump(doc(), fh)
        run = subprocess.run([sys.executable, os.path.join(ROOT, 'scripts', 'check_match_events_cycle.py'), path],
                             capture_output=True, text=True)
        self.assertEqual(run.returncode, 1)
        self.assertIn('::error title=match events cycle::', run.stdout)

    def test_the_cli_exits_0_on_a_quiet_cycle(self):
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        path = os.path.join(root, 'm.json')
        import json
        with open(path, 'w', encoding='utf-8') as fh:
            json.dump(doc(due_by_age=0, fresh=45, skipped=0, skipped_reasons={}), fh)
        run = subprocess.run([sys.executable, os.path.join(ROOT, 'scripts', 'check_match_events_cycle.py'), path],
                             capture_output=True, text=True)
        self.assertEqual(run.returncode, 0)
        self.assertEqual(run.stdout.strip(), '')


class TheBuilderPublishesWhatTheGuardReads(unittest.TestCase):
    """The guard can only be as good as the counters the builder puts on the file."""

    def test_the_builder_publishes_the_reasons_the_fresh_count_and_the_due_count(self):
        src = open(os.path.join(ROOT, 'scripts', 'build_match_events.py'), encoding='utf-8').read()
        for key in ("skipped_reasons=_reasons", "skipped=len(skipped)", "fresh=fresh", "due_by_age=due_by_age"):
            self.assertIn(key, src, 'the builder must publish %s for the guard to read it' % key)
        self.assertIn('_reasons[_r] = _reasons.get(_r, 0) + 1', src)


if __name__ == '__main__':
    unittest.main()
