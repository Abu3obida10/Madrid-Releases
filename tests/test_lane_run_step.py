"""One command failing records itself and lets the lane publish.

Pipeline parent 2026-12-10: the channels step ran six commands behind `|| rc=1` and ended in `exit $rc`, so one
failure skipped the commit step entirely. These are the three properties of the replacement: a failure is recorded
with its output, the lane still exits 0, and the post-push check is what turns it red.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if os.path.join(ROOT, 'scripts') not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import lane_run_step as L                                                # noqa: E402
import check_lane_steps as C                                            # noqa: E402


class OneStepFalling(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self._out = L.rec.OUT_DIR
        L.rec.OUT_DIR = os.path.join(self.dir, 'lane_steps')

    def tearDown(self):
        L.rec.OUT_DIR = self._out

    def test_a_failing_command_is_recorded_and_the_lane_carries_on(self):
        doc = L.run('a_reader', [sys.executable, '-c',
                                 'import sys; print("403 from the source"); sys.exit(3)'],
                    log_dir=self.dir, now='2026-12-10T12:00:00Z')
        self.assertEqual(3, doc['exit_code'])
        self.assertFalse(doc['ok'])
        self.assertIn('403 from the source', ' '.join(doc['log_tail']))
        with open(os.path.join(L.rec.OUT_DIR, 'a_reader.json'), encoding='utf-8') as fh:
            self.assertEqual(3, json.load(fh)['exit_code'])

    def test_the_post_push_check_is_what_turns_it_red(self):
        L.run('a_reader', [sys.executable, '-c', 'import sys; sys.exit(1)'], log_dir=self.dir)
        L.run('a_writer', [sys.executable, '-c', 'pass'], log_dir=self.dir)
        bad, seen = C.failures(L.rec.OUT_DIR)
        self.assertEqual(['a_reader', 'a_writer'], sorted(seen))
        self.assertEqual(['a_reader'], [b[0] for b in bad])

    def test_main_exits_zero_for_a_failure_unless_the_step_is_required(self):
        self.assertEqual(0, L.main(['--step', 'a_reader', '--log-dir', self.dir,
                                    '--', sys.executable, '-c', 'import sys; sys.exit(5)']))
        self.assertEqual(1, L.main(['--step', 'a_reader', '--log-dir', self.dir, '--required',
                                    '--', sys.executable, '-c', 'import sys; sys.exit(5)']))

    def test_a_passing_command_records_ok(self):
        doc = L.run('a_writer', [sys.executable, '-c', 'print("wrote 797 rows")'], log_dir=self.dir)
        self.assertTrue(doc['ok'])
        self.assertEqual(0, doc['exit_code'])


if __name__ == '__main__':
    unittest.main()
