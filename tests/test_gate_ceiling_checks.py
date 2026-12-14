"""A ceiling has to move with the file it measures, and a repeat has to be countable.

2026-12-10: STATS_CONFLICT_CEILING sat at 60 while the published stats file carried 5, so the stale line fired in
42 of the last 50 gate runs and nobody lowered it - a finding that repeats every run has stopped being one. And
FINISHED_ROWS_BASELINE = 364 sat above the 293 finished rows the centre carries since the 34-competition ceiling,
so the goals ceiling check was skipped on every run: a guard that silenced a guard, silently.
"""
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
sys.path.insert(0, os.path.join(ROOT, 'scripts', 'feed_gate'))

spec = importlib.util.spec_from_file_location(
    'vf', os.path.join(ROOT, 'scripts', 'feed_gate', 'validate_feeds.py'))
vf = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vf)


class CeilingsMove(unittest.TestCase):

    def test_the_stats_conflict_ceiling_is_the_value_the_file_carries(self):
        # 5 is what the published match_stats.json carried when this moved; the line fires when it drifts
        self.assertEqual(vf.STATS_CONFLICT_CEILING, 5)

    def test_no_frozen_finished_rows_baseline_survives(self):
        self.assertFalse(hasattr(vf, 'FINISHED_ROWS_BASELINE'),
                         'a finished-rows baseline that stops describing the file silently skips the ceiling checks '
                         'that sit behind it')

    def test_the_stale_message_names_the_value_to_write(self):
        with open(os.path.join(ROOT, 'scripts', 'feed_gate', 'validate_feeds.py'), encoding='utf-8') as fh:
            src = fh.read()
        self.assertIn('STATS_CONFLICT_CEILING = %d in this commit', src,
                      'the line has to say what to write, not just "lower it"')

    def test_a_repeat_is_counted_from_the_history(self):
        runs = [
            {'findings': [{'check': 'stats_conflict_ceiling_stale', 'count': 55}]},
            {'findings': [{'check': 'other', 'count': 1}]},
            {'findings': [{'check': 'stats_conflict_ceiling_stale', 'count': 55},
                          {'check': 'other', 'count': 2}]},
        ]
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        path = os.path.join(d, 'history.json')
        with open(path, 'w', encoding='utf-8') as fh:
            json.dump({'schema': 2, 'kept': 50, 'runs': runs}, fh)
        self.assertEqual(vf.ceiling_repeats({'history_path': path}, 'stats_conflict_ceiling_stale'), (2, 3))

    def test_no_history_is_zero_not_an_exception(self):
        self.assertEqual(vf.ceiling_repeats({'history_path': '/nonexistent/history.json'}, 'x'), (0, 0))
        self.assertEqual(vf.ceiling_repeats({}, 'x'), (0, 0))


if __name__ == '__main__':
    unittest.main()
