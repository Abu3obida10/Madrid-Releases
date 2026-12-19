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

class TheAgeIsMeasuredFromTheStartOfTheRun(unittest.TestCase):
    """2026-12-16 (parent): a run that spends 24 minutes reading is not late because 24 minutes passed.

    Run 49709788145 started 03:24:59Z against match_channels.json stamped 02:34:32Z - 50 minutes, inside the limit -
    and was refused at 03:49:19Z for the same file, now 1.25 hours old, that had not moved while the lane worked.
    """

    def _run(self, started, file_hours_ago, records_hours_ago=0.0, max_hours=None):
        with tempfile.TemporaryDirectory() as tmp:
            _all(tmp, records_hours_ago)
            argv = [tmp, '--channels-file', _file(tmp, file_hours_ago)]
            if max_hours is not None:
                argv += ['--max-stale-hours', str(max_hours)]
            was = os.environ.get('RUN_STARTED_UTC')
            os.environ['RUN_STARTED_UTC'] = started
            try:
                return guard.main(argv)
            finally:
                if was is None:
                    os.environ.pop('RUN_STARTED_UTC', None)
                else:
                    os.environ['RUN_STARTED_UTC'] = was

    def _run_without_the_variable(self, file_hours_ago, max_hours):
        with tempfile.TemporaryDirectory() as tmp:
            _all(tmp, 0.0)
            was = os.environ.pop('RUN_STARTED_UTC', None)
            try:
                return guard.main([tmp, '--channels-file', _file(tmp, file_hours_ago),
                                   '--max-stale-hours', str(max_hours)])
            finally:
                if was is not None:
                    os.environ['RUN_STARTED_UTC'] = was

    def test_the_instant_is_the_run_start_and_not_the_run_end(self):
        # Run 49709788145: the file was 50 minutes old when the run started, and 1.25 hours old when it finished.
        self.assertEqual(0, self._run(_stamp(0.0), 0.83))                       # read at the start: inside 1.68 h
        self.assertEqual(1, self._run_without_the_variable(1.25, 1.0))          # read at the end, flat hour: refused

    def test_the_limit_is_the_lanes_own_shape(self):
        expected = (guard.CYCLE_MINUTES + guard.RUN_MINUTES_MEASURED + guard.MARGIN_MINUTES) / 60.0
        self.assertAlmostEqual(expected, guard.MAX_STALE_HOURS, places=6)
        self.assertGreater(guard.MAX_STALE_HOURS, 1.0)

    def test_a_lane_that_stops_is_still_caught(self):
        # Two cycles with no new write is past the limit even measured from the start.
        self.assertEqual(1, self._run(_stamp(0.0), 2.5))

    def test_a_run_without_the_variable_says_so(self):
        with tempfile.TemporaryDirectory() as tmp:
            _all(tmp, 0.0)
            was = os.environ.pop('RUN_STARTED_UTC', None)
            try:
                self.assertEqual(0, guard.main([tmp, '--channels-file', _file(tmp)]))
            finally:
                if was is not None:
                    os.environ['RUN_STARTED_UTC'] = was
        self.assertIsNone(guard.run_started())



class TheAgeCannotBeNegative(unittest.TestCase):
    """Run #501 printed lane_steps_stale_hours -0.47, because the newest record was written during the run it was
    measured against. An age cannot be measured from an instant before the thing existed, so the question is asked
    of the right population instead - and a record no run can explain is refused, not clamped to zero.
    """

    def test_a_record_written_during_this_run_is_not_an_age(self):
        with tempfile.TemporaryDirectory() as tmp:
            _all(tmp, hours_ago=0.5)                       # existed when the run started
            _record(tmp, 'merge_log_last_writer', hours_ago=0.0)  # written after it started
            started = NOW - datetime.timedelta(hours=0.25)
            out = guard.staleness(tmp, now=started, not_after=started)
            self.assertIsNotNone(out['hours'])
            self.assertGreaterEqual(out['hours'], 0.0, 'an age is never negative')
            self.assertEqual(0.25, out['hours'], 'the newest record that existed at the start')
            self.assertEqual(['merge_log_last_writer'], [n for n, _ in out['written_during_this_run']])
            self.assertIsNone(out['dated_after_the_wall_clock'])

    def test_a_record_dated_after_the_wall_clock_is_refused_by_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            _all(tmp, hours_ago=0.5)
            _record(tmp, 'from_the_future', hours_ago=-2.0)  # two hours ahead of now
            out = guard.staleness(tmp, now=NOW)
            self.assertEqual('from_the_future', out['dated_after_the_wall_clock'][0])
            self.assertNotEqual('from_the_future', out['newest_step'], 'a future record is not the newest record')

    def test_a_file_published_after_the_run_started_is_healthy_not_a_negative_age(self):
        """2026-12-19 (parent 05:02 EET): the direction was wrong, not the limit.

        A stamp written after this run started means another lane published a newer file while this one ran. That
        is the outcome, and the age is measured from the wall clock, not from the instant before the file existed.
        """
        with tempfile.TemporaryDirectory() as tmp:
            started = NOW - datetime.timedelta(hours=1)
            out = guard.file_staleness(_file(tmp, hours_ago=0.0), now=NOW, run_start=started)
            self.assertEqual(0.0, out['hours'])
            self.assertEqual(started.strftime('%Y-%m-%dT%H:%M:%SZ'), out['moved_after_run_start'])
            self.assertNotIn('error', out)

    def test_the_run_passes_when_another_lane_published_a_newer_file_inside_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            _all(tmp, hours_ago=1.5)
            started = (NOW - datetime.timedelta(hours=1)).strftime('%Y-%m-%dT%H:%M:%SZ')
            was = os.environ.get('RUN_STARTED_UTC')
            os.environ['RUN_STARTED_UTC'] = started
            try:
                self.assertEqual(0, guard.main([tmp, '--channels-file', _file(tmp, hours_ago=0.0)]))
            finally:
                if was is None:
                    os.environ.pop('RUN_STARTED_UTC', None)
                else:
                    os.environ['RUN_STARTED_UTC'] = was

    def test_a_stamp_ahead_of_the_wall_clock_is_still_refused(self):
        # the other direction: a file stamped in the future is a clock or a computation, and no age can be read off
        with tempfile.TemporaryDirectory() as tmp:
            out = guard.file_staleness(_file(tmp, hours_ago=-2.0), now=NOW)
            self.assertIsNone(out['hours'])
            self.assertIn('later than the wall clock', out['error'])


class ARunThatWroteEveryRecordIsFreshNotUnknown(unittest.TestCase):
    """2026-12-19 (parent 07:34 EET): run #610 wrote sixteen records inside itself and the guard refused it.

    The guard measures the age of the records that existed when the run started. Once every step of the lane
    records itself, that population is empty for the whole run, and the guard called the freshest possible state
    "no record says when it ran". A guard that goes red because everything works teaches people to scroll past red.
    The change is narrow: an empty pre-run population with a full in-run one passes and says how many it saw. A step
    that stops being called leaves its record behind, so its population is not empty and it is still caught.
    """

    def _run(self, records_hours_ago, started_hours_ago=1.0, file_hours_ago=0.0):
        with tempfile.TemporaryDirectory() as tmp:
            _all(tmp, records_hours_ago)
            started = (NOW - datetime.timedelta(hours=started_hours_ago)).strftime('%Y-%m-%dT%H:%M:%SZ')
            was = os.environ.get('RUN_STARTED_UTC')
            os.environ['RUN_STARTED_UTC'] = started
            try:
                return guard.main([tmp, '--channels-file', _file(tmp, file_hours_ago)])
            finally:
                if was is None:
                    os.environ.pop('RUN_STARTED_UTC', None)
                else:
                    os.environ['RUN_STARTED_UTC'] = was

    def test_every_record_written_inside_the_run_passes(self):
        self.assertEqual(0, self._run(records_hours_ago=0.0))

    def test_it_says_how_many_records_it_saw(self):
        with tempfile.TemporaryDirectory() as tmp:
            _all(tmp, 0.0)
            started = NOW - datetime.timedelta(hours=1)
            out = guard.staleness(tmp, now=started, not_after=started)
            self.assertIsNone(out['hours'])
            self.assertEqual(len(guard.EXPECTED_STEPS), len(out['written_during_this_run']))

    def test_the_607_state_still_fails_after_this_change(self):
        """The record this guard was refusing before the change, kept as a test so nobody deletes the guard as
        "the one that lies".

        2026-12-19: run #607 refused the lane at 24.84 hour(s) on the orphan record below - `register_discovered_
        channels` written on 18 December by the lane that used to call it, sitting beside the records this run wrote.
        The measurement that proved the change did not widen the blindness was the same fixture after it: 27.10
        hour(s), still refused. The age moves with the clock; what may not move is the verdict.
        """
        with tempfile.TemporaryDirectory() as tmp:
            for step in guard.EXPECTED_STEPS:
                _record(tmp, step, hours_ago=0.0)          # this run wrote every step it still runs
            _record(tmp, 'register_discovered_channels', hours_ago=27.0)   # nobody calls this one any more
            started = (NOW - datetime.timedelta(hours=1)).strftime('%Y-%m-%dT%H:%M:%SZ')
            was = os.environ.get('RUN_STARTED_UTC')
            os.environ['RUN_STARTED_UTC'] = started
            try:
                self.assertEqual(1, guard.main([tmp, '--channels-file', _file(tmp, hours_ago=0.0)]))
            finally:
                if was is None:
                    os.environ.pop('RUN_STARTED_UTC', None)
                else:
                    os.environ['RUN_STARTED_UTC'] = was
            out = guard.staleness(tmp, now=NOW - datetime.timedelta(hours=1),
                                  not_after=NOW - datetime.timedelta(hours=1))
            self.assertGreater(out['hours'], guard.MAX_STALE_HOURS)
            self.assertEqual('register_discovered_channels', out['newest_step'])

    def test_a_step_that_stopped_leaves_its_record_and_is_still_caught(self):
        with tempfile.TemporaryDirectory() as tmp:
            _record(tmp, 'a_step_nobody_calls_any_more', hours_ago=5.0)
            for step in guard.EXPECTED_STEPS:
                _record(tmp, step, hours_ago=0.0)
            started = (NOW - datetime.timedelta(hours=1)).strftime('%Y-%m-%dT%H:%M:%SZ')
            was = os.environ.get('RUN_STARTED_UTC')
            os.environ['RUN_STARTED_UTC'] = started
            try:
                self.assertEqual(1, guard.main([tmp, '--channels-file', _file(tmp, hours_ago=0.0)]))
            finally:
                if was is None:
                    os.environ.pop('RUN_STARTED_UTC', None)
                else:
                    os.environ['RUN_STARTED_UTC'] = was

    def test_a_failed_record_still_fails_when_every_record_is_this_runs(self):
        with tempfile.TemporaryDirectory() as tmp:
            _all(tmp, 0.0)
            _record(tmp, 'refresh_channels', hours_ago=0.0, code=1)
            started = (NOW - datetime.timedelta(hours=1)).strftime('%Y-%m-%dT%H:%M:%SZ')
            was = os.environ.get('RUN_STARTED_UTC')
            os.environ['RUN_STARTED_UTC'] = started
            try:
                self.assertEqual(1, guard.main([tmp, '--channels-file', _file(tmp, hours_ago=0.0)]))
            finally:
                if was is None:
                    os.environ.pop('RUN_STARTED_UTC', None)
                else:
                    os.environ['RUN_STARTED_UTC'] = was


if __name__ == '__main__':
    unittest.main()
