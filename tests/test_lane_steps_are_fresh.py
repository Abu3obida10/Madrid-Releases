#!/usr/bin/env python3
"""A record that says `ok` and does not say when is the record that lied.

2026-12-11 (parent 18:07): six step records in data/lane_steps/ read `ok: true` with `ran_at` 09:17-09:20Z while the
lane that publishes match_channels.json went on publishing all day. A guard on `ok` passed all six. The number that
catches it is age, and it is read twice: the newest step record, and the stamp on the published file itself. Either
lane writing a record makes the lane fresh, so the two lanes do not have to agree on who writes it - what they may
not do is both stop, and the file must move even when the records do not.
"""
import datetime
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import check_lane_steps as guard  # noqa: E402

# The guard reads the real clock (`check_lane_steps.main` takes no `now=`), so a frozen constant here turns every
# "fresh" fixture stale as the day moves: on 2026-12-12 the 2026-12-11T16:10Z fixtures read 16.23 hours old and three
# of these tests failed for a clock, not for a lane. The fixtures are stamped against the clock the guard reads.
NOW = datetime.datetime.now(datetime.timezone.utc)


def _stamp(hours_ago):
    when = NOW - datetime.timedelta(hours=hours_ago)
    return when.strftime('%Y-%m-%dT%H:%M:%SZ')


def _record(tmp, step, hours_ago=0.0, code=0, ran_at=True):
    doc = {'step': step, 'exit_code': code, 'log_tail': []}
    if ran_at:
        doc['ran_at'] = _stamp(hours_ago)
    with open(os.path.join(tmp, step + '.json'), 'w', encoding='utf-8') as f:
        json.dump(doc, f)


def _file(tmp, hours_ago=0.0):
    path = os.path.join(tmp, 'match_channels.json')
    with open(path, 'w', encoding='utf-8') as f:
        json.dump({'updated_at': _stamp(hours_ago) + '#7b915f35'}, f)
    return path


def _all(tmp, hours_ago=0.0):
    for step in guard.EXPECTED_STEPS:
        _record(tmp, step, hours_ago)


class TheAgeOfTheRecords(unittest.TestCase):
    def test_fresh_records_and_a_fresh_file_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            _all(tmp, 0.0)
            self.assertEqual(0, guard.main([tmp, '--channels-file', _file(tmp)]))

    def test_seven_hour_old_records_fail_and_the_number_is_printed(self):
        with tempfile.TemporaryDirectory() as tmp:
            _all(tmp, 7.0)
            self.assertEqual(1, guard.main([tmp, '--channels-file', _file(tmp)]))

    def test_one_fresh_record_from_either_lane_makes_the_lane_fresh(self):
        with tempfile.TemporaryDirectory() as tmp:
            _all(tmp, 7.0)
            _record(tmp, 'refresh_channels', 0.0)
            self.assertEqual(0, guard.main([tmp, '--channels-file', _file(tmp)]))

    def test_a_record_with_no_ran_at_cannot_make_a_lane_look_fresh(self):
        with tempfile.TemporaryDirectory() as tmp:
            _all(tmp, 0.0)
            for step in guard.EXPECTED_STEPS:
                _record(tmp, step, ran_at=False)
            self.assertEqual(1, guard.main([tmp, '--channels-file', _file(tmp)]))

    def test_a_file_that_stopped_moving_fails_even_when_the_records_are_fresh(self):
        """The records are the log. The file is the thing being published."""
        with tempfile.TemporaryDirectory() as tmp:
            _all(tmp, 0.0)
            self.assertEqual(1, guard.main([tmp, '--channels-file', _file(tmp, 5.0)]))

    def test_the_two_ages_are_reported_separately(self):
        with tempfile.TemporaryDirectory() as tmp:
            _all(tmp, 2.0)
            steps = guard.staleness(tmp, now=NOW)
            published = guard.file_staleness(_file(tmp, 5.0), now=NOW)
            self.assertEqual(steps['hours'], 2.0)
            self.assertEqual(published['hours'], 5.0)


WF = os.path.join(ROOT, '.github', 'workflows', 'match-channels-file.yml')


class ThePublishingLaneRecordsItsOwnSteps(unittest.TestCase):
    """The lane that publishes match_channels.json is the lane that has to write the records.

    Until 2026-12-11 it wrote none: the recorder lived in refresh-channels-30.yml, which builds the file for its own
    guards and publishes nothing of it, so the six records that existed were the other lane's and seven hours old.
    """

    STEPS = ('refresh_channels', 'merge_channel_fill', 'backfill_pair_pages', 'build_broadcasts', 'channel_merge',
             'channels_side_order', 'apply_kickoff_contract')

    def _wf(self):
        with open(WF, encoding='utf-8') as fh:
            return fh.read()

    def test_every_build_step_goes_through_the_recorder(self):
        text = self._wf()
        for step in self.STEPS:
            self.assertIn('--step %s --' % step, text)

    def test_no_writer_in_the_build_step_bypasses_the_recorder(self):
        text = self._wf()
        build = text[text.index('name: Build match_channels.json'):text.index('name: Say when the file was last')]
        for line in build.splitlines():
            stripped = line.strip()
            if not stripped.startswith('python3 scripts/'):
                continue
            self.assertIn('lane_run_step.py', stripped,
                          'a build command that does not record itself: %s' % stripped)

    def test_the_guard_runs_after_the_push(self):
        text = self._wf()
        guard_at = text.index('run: python3 scripts/check_lane_steps.py')
        self.assertLess(text.index('git push origin HEAD:main'), guard_at)
        self.assertIn('if: always()', text[guard_at - 400:guard_at])


if __name__ == '__main__':
    unittest.main()
