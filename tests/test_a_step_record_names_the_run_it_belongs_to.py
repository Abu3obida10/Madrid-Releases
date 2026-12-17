#!/usr/bin/env python3
"""A step record names the run that wrote it, or the withhold rule can never see proof.

2026-12-17 (parent 12:00 Cairo). `data/lane_steps/channel_merge.json` on main carried `ok: true` and no run id, so
`withhold_a_file_a_failed_step_built.py` printed `None / None` and withheld `match_channels.json` on every cycle.
The record now takes the run id and attempt GitHub gives every job.
"""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import record_lane_step


class TheRecordNamesItsRun(unittest.TestCase):
    def _record(self, env):
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, env, clear=False):
            log = os.path.join(d, 'l.log')
            with open(log, 'w', encoding='utf-8') as fh:
                fh.write('ok\n')
            doc = record_lane_step.record('channel_merge', 0, log, out_dir=d)
            return doc

    def test_the_run_id_and_attempt_are_written_from_the_environment(self):
        doc = self._record({'GITHUB_RUN_ID': '50020292794', 'GITHUB_RUN_ATTEMPT': '1'})
        self.assertEqual(doc['extra']['run_id'], '50020292794')
        self.assertEqual(doc['extra']['attempt'], '1')

    def test_the_proof_reader_sees_the_run_that_wrote_the_record(self):
        doc = self._record({'GITHUB_RUN_ID': '50020292794', 'GITHUB_RUN_ATTEMPT': '1'})
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import withhold_a_file_a_failed_step_built as w
        self.assertEqual(w._run_id(doc), ('50020292794', '1'))

    def test_no_run_in_the_environment_writes_no_run_id(self):
        doc = self._record({'GITHUB_RUN_ID': '', 'GITHUB_RUN_ATTEMPT': ''})
        self.assertNotIn('run_id', (doc.get('extra') or {}))

    def test_an_extra_the_caller_passed_survives(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {'GITHUB_RUN_ID': '9'}, clear=False):
            log = os.path.join(d, 'l.log')
            open(log, 'w').write('ok\n')
            doc = record_lane_step.record('channel_merge', 0, log, out_dir=d, extra={'rows': 1285})
            self.assertEqual(doc['extra']['rows'], 1285)
            self.assertEqual(doc['extra']['run_id'], '9')


if __name__ == '__main__':
    unittest.main()
