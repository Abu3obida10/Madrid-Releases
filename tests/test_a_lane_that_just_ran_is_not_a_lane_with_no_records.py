"""All records written during the run is a lane that just ran, not a lane with no records.

Run #610 (2026-12-19T05:27:03Z) printed, in the same log, `lane_steps_written_during_this_run 16` and
`::error::CHANNELS LANE: no record says when it ran - every record has no usable ran_at`, and failed a lane whose
sixteen records were all written inside it. The fix landed on main from the parent's 07:34 EET note; this test
holds the behaviour so it cannot come back.
"""
import datetime
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'scripts'))
import check_lane_steps as cls  # noqa: E402


def _write(directory, step, ran_at, code=0):
    with open(os.path.join(directory, step + '.json'), 'w', encoding='utf-8') as fh:
        json.dump({'schema': 'lane-step-last-run/1', 'step': step, 'ran_at': ran_at,
                   'last_run_at': ran_at, 'exit_code': code, 'ok': code == 0, 'log_tail': []}, fh)


class AllRecordsFromThisRunIsAPass(unittest.TestCase):
    def test_every_record_written_during_the_run_leaves_no_population_to_age(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_start = datetime.datetime(2026, 12, 19, 4, 49, 35, tzinfo=datetime.timezone.utc)
            now = datetime.datetime(2026, 12, 19, 5, 27, 3, tzinfo=datetime.timezone.utc)
            for step in ('forward_walk', 'refresh_channels'):
                _write(tmp, step, '2026-12-19T05:26:57Z')
            steps = cls.staleness(tmp, now=now, not_after=run_start)
            self.assertIsNone(steps['hours'])
            self.assertEqual(len(steps['written_during_this_run']), 2)

    def test_the_run_passes_when_all_its_records_are_its_own(self):
        with tempfile.TemporaryDirectory() as tmp:
            for step in cls.EXPECTED_STEPS:
                _write(tmp, step, '2026-12-19T05:26:57Z')
            # the file lives outside the records directory: anything inside it is read as a step record
            channels = os.path.join(tempfile.mkdtemp(), 'match_channels.json')
            with open(channels, 'w', encoding='utf-8') as fh:
                json.dump({'updated_at': '2026-12-19T05:20:00Z'}, fh)
            old = os.environ.get('RUN_STARTED_UTC')
            os.environ['RUN_STARTED_UTC'] = '2026-12-19T04:49:35Z'
            try:
                code = cls.main([tmp, '--channels-file', channels, '--max-stale-hours=9'])
            finally:
                if old is None:
                    os.environ.pop('RUN_STARTED_UTC', None)
                else:
                    os.environ['RUN_STARTED_UTC'] = old
            self.assertEqual(code, 0)

    def test_a_record_with_no_usable_stamp_still_says_so(self):
        with tempfile.TemporaryDirectory() as tmp:
            _write(tmp, 'forward_walk', 'never')
            steps = cls.staleness(tmp, now=datetime.datetime(2026, 12, 19, 5, 0, tzinfo=datetime.timezone.utc))
            self.assertIsNone(steps['hours'])
            self.assertEqual(steps['written_during_this_run'], [])
            self.assertEqual(steps['unstamped'], ['forward_walk'])


if __name__ == '__main__':
    unittest.main()
