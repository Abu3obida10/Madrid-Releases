#!/usr/bin/env python3
"""A failed run leaves a record here, written from GitHub's answer and not from its log.

Owner 2026-12-18 (parent 03:16 Cairo). Measured that night: refresh-centre #3728 failed at "Rebuild, state, commit,
push" and health/last_build_failure.txt still named a run from 20:42 - the failing run wrote its own record and could
not push it, because the push is what broke.
"""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import guard_a_failed_run_is_recorded as g  # noqa: E402

RUN = {'id': 50195591755, 'run_attempt': 1, 'head_sha': '22a2835f26baa04b830bb0e1ebb128d0fca083a5',
       'created_at': '2026-12-18T00:47:56Z', 'conclusion': 'failure'}


class TheRecordNamesTheRun(unittest.TestCase):
    def test_the_record_carries_the_run_the_sha_the_step_and_the_error_lines(self):
        with tempfile.TemporaryDirectory() as tmp:
            text = g.write_record(tmp, 'refresh-centre.yml', RUN, ['refresh / Rebuild, state, commit, push'],
                                  ['[failure] centre: stopped after 4 attempt(s)'])
            self.assertIn('run: 50195591755', text)
            self.assertIn('sha: 22a2835f', text)
            self.assertIn('failed step: refresh / Rebuild, state, commit, push', text)
            self.assertIn('centre: stopped after 4 attempt(s)', text)
            self.assertTrue(os.path.exists(os.path.join(tmp, 'health', 'failures', '50195591755.txt')))

    def test_the_headline_record_names_the_newest_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            g.write_record(tmp, 'refresh-centre.yml', RUN, ['refresh / build'], ['[failure] a'])
            old = dict(RUN, id=1, created_at='2026-12-17T00:00:00Z')
            g.write_record(tmp, 'refresh-match-details.yml', old, ['refresh / build'], ['[failure] b'])
            g.write_latest(tmp, '50195591755')
            with open(os.path.join(tmp, 'health', 'last_build_failure.txt'), encoding='utf-8') as f:
                head = f.read()
            self.assertIn('run: 50195591755', head)

    def test_a_recorded_run_is_read_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            g.write_record(tmp, 'refresh-centre.yml', RUN, ['refresh / build'], [])
            g.write_latest(tmp, '50195591755')
            self.assertEqual('50195591755', g.recorded_run(tmp))

    def test_no_record_reads_as_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(g.recorded_run(tmp))


if __name__ == '__main__':
    unittest.main()
