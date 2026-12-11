"""A guard that finds nothing must not report success.

Measured 2026-12-11: `data/lane_steps/` does not exist on main, `record_lane_step.py` is called for one step of
six, and `check_lane_steps.py` returned 0 because `glob` over a missing directory is an empty list - so the lane's
own "did every reader step finish" guard was green on zero records for as long as it existed.
"""
import datetime
import json
import os
import tempfile
import unittest

from scripts import check_lane_steps as guard


class NothingRecordedIsAFailure(unittest.TestCase):
    def test_a_missing_directory_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(1, guard.main([os.path.join(tmp, 'lane_steps'), '--channels-file', self._fresh_file(tmp)]))

    def test_an_empty_directory_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(1, guard.main([tmp, '--channels-file', self._fresh_file(tmp)]))

    def _write(self, tmp, step, code=0):
        # 2026-12-11: a record now has to say when it ran - a record with no `ran_at` cannot make a lane look
        # fresh, and the guard fails on it. Every fixture here is stamped now, so each test still judges only the
        # thing it is named for.
        stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
        with open(os.path.join(tmp, step + '.json'), 'w', encoding='utf-8') as f:
            json.dump({'step': step, 'ran_at': stamp, 'exit_code': code, 'log_tail': []}, f)

    def _fresh_file(self, tmp):
        stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
        path = os.path.join(tmp, 'match_channels.json')
        with open(path, 'w', encoding='utf-8') as f:
            json.dump({'updated_at': stamp + '#deadbeef'}, f)
        return path

    def test_every_expected_step_clean_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            for step in guard.EXPECTED_STEPS:
                self._write(tmp, step)
            self.assertEqual(0, guard.main([tmp, '--channels-file', self._fresh_file(tmp)]))

    def test_one_missing_expected_step_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            for step in guard.EXPECTED_STEPS[:-1]:
                self._write(tmp, step)
            self.assertEqual(1, guard.main([tmp, '--channels-file', self._fresh_file(tmp)]),
                             'a step that never recorded must fail the guard')

    def test_a_failed_record_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
            with open(os.path.join(tmp, 'forward_walk.json'), 'w', encoding='utf-8') as f:
                json.dump({'step': 'forward_walk', 'ran_at': stamp, 'exit_code': 2, 'log_tail': ['boom']}, f)
            self.assertEqual(1, guard.main([tmp, '--channels-file', self._fresh_file(tmp)]))


if __name__ == '__main__':
    unittest.main()
