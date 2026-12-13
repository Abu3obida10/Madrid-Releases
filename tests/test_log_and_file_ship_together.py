"""The merge log and the file it describes go into one commit, or neither does."""
import os
import unittest

from scripts import log_and_file_ship_together as guard

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHA = 'a' * 64


class TheLogMayNotShipAlone(unittest.TestCase):
    def test_a_written_log_without_the_file_fails(self):
        problems = guard.check({'last_attempt': {'outcome': 'wrote', 'describes_sha256': SHA}}, [], SHA)
        self.assertEqual(['match_channels.json is not in this commit'], problems)

    def test_a_written_log_with_a_different_file_fails(self):
        problems = guard.check({'last_attempt': {'outcome': 'wrote', 'describes_sha256': SHA}},
                               ['match_channels.json'], 'b' * 64)
        self.assertTrue(any('the log describes' in p for p in problems), problems)

    def test_the_two_together_pass(self):
        self.assertEqual([], guard.check({'last_attempt': {'outcome': 'wrote', 'describes_sha256': SHA}},
                                         ['match_channels.json'], SHA))

    def test_a_file_the_lane_discards_is_not_demanded_in_the_commit(self):
        """2026-12-12 (parent): refresh-channels-30 builds match_channels.json and publishes it from another lane, so
        the commit requirement does not apply to it - 32 of its last 50 runs went red on exactly this."""
        problems = guard.check({'last_attempt': {'outcome': 'wrote', 'describes_sha256': SHA}}, [], SHA,
                               discarded=('match_channels.json',))
        self.assertEqual([], problems)

    def test_the_sha_is_still_checked_for_a_discarded_file(self):
        problems = guard.check({'last_attempt': {'outcome': 'wrote', 'describes_sha256': SHA}}, [], 'b' * 64,
                               discarded=('match_channels.json',))
        self.assertTrue(any('the log describes' in p for p in problems), problems)

    def test_the_exception_does_not_reach_a_file_that_was_not_named(self):
        problems = guard.check({'last_attempt': {'outcome': 'wrote', 'describes_sha256': SHA}}, [], SHA,
                               discarded=('some_other.json',))
        self.assertEqual(['match_channels.json is not in this commit'], problems)

    def test_the_discarded_flag_reads_both_ways_round(self):
        """2026-12-12: the workflow passes `--discarded match_channels.json`, and this parser only read the `=` form,
        so it collected the flag itself - 23 consecutive failures of the channels lane since 2026-12-11T20:25Z and the
        kickoff queue frozen behind them. The tests above call check() directly, which is why they never saw it."""
        for argv in (['--discarded', 'match_channels.json'], ['--discarded=match_channels.json']):
            self.assertEqual(['match_channels.json'], guard.discarded_from(argv), argv)

    def test_the_discarded_flag_never_returns_the_flag_itself(self):
        self.assertEqual([], guard.discarded_from(['--discarded']))
        self.assertEqual([], guard.discarded_from([]))

    def test_the_built_sha_is_read_both_ways_round(self):
        for argv in (['--built-sha', 'c' * 64], ['--built-sha=' + 'c' * 64]):
            self.assertEqual('c' * 64, guard.built_sha_from(argv), argv)
        self.assertIsNone(guard.built_sha_from(['--discarded', 'match_channels.json']))

    def test_a_cycle_that_wrote_nothing_is_not_judged(self):
        self.assertEqual([], guard.check({'last_attempt': {'outcome': 'no_change'}}, [], None))


class ARefusalThatWouldFreezeTheFileIsAWarning(unittest.TestCase):
    """2026-12-13 (parent 01:55 Cairo): the guard may not stop a lane that has already built the file.

    Measured: refresh-channels-30 went red on this guard on every cycle from 22:32Z - the log described
    6c753313f483d33d and the file that run built was 26ba2817c3c91db4 - and match_channels.json stood still for
    over an hour behind it. The comparison stays; the stop goes, and only for a lane that asks for it.
    """

    PROBLEMS = ['match_channels.json is 26ba2817c3c91db4, the log describes 6c753313f483d33d']

    def test_a_mismatch_reported_warns_and_lets_the_run_continue(self):
        code, line = guard.report(self.PROBLEMS, warn_only=True)
        self.assertEqual(0, code)
        self.assertTrue(line.startswith('::warning::'), line)
        self.assertIn('26ba2817c3c91db4', line)
        self.assertIn('6c753313f483d33d', line)

    def test_the_same_mismatch_still_refuses_when_the_lane_did_not_ask(self):
        code, line = guard.report(self.PROBLEMS, warn_only=False)
        self.assertEqual(1, code)
        self.assertTrue(line.startswith('::error::'), line)

    def test_a_clean_pair_says_nothing_either_way(self):
        self.assertEqual((0, None), guard.report([], warn_only=True))
        self.assertEqual((0, None), guard.report([], warn_only=False))

    def test_the_flag_is_read_off_the_command_line(self):
        self.assertTrue(guard.warn_only_from(['--discarded', 'match_channels.json', '--warn-only']))
        self.assertFalse(guard.warn_only_from(['--discarded', 'match_channels.json']))


class TheLaneAsksForTheWarningAndRestampsLast(unittest.TestCase):
    """The two halves of the same fix, read off the workflows: the guard warns, and the log is pointed at the file
    after the last writer rather than at whatever the build step left behind."""

    def setUp(self):
        with open(os.path.join(ROOT, '.github', 'workflows', 'refresh-channels-30.yml'), encoding='utf-8') as fh:
            self.lane = fh.read()
        with open(os.path.join(ROOT, '.github', 'workflows', 'match-channels-file.yml'), encoding='utf-8') as fh:
            self.publisher = fh.read()

    def test_the_guard_is_called_with_warn_only(self):
        calls = [ln for ln in self.lane.splitlines() if 'log_and_file_ship_together.py' in ln and '--discarded' in ln]
        self.assertTrue(calls, 'the channels lane no longer calls the guard')
        for line in calls:
            self.assertIn('--warn-only', line, line.strip())

    def test_the_log_is_restamped_after_the_last_writer_and_before_the_commit(self):
        restamp = self.lane.index('--step merge_log_last_writer')
        last_writer = self.lane.index('stamp_only_files.py --drop')
        staged = self.lane.index("git add -A -- . ':(exclude)match_channels.json'")
        self.assertLess(last_writer, restamp, 'the restamp still runs before the last writer')
        self.assertLess(restamp, staged, 'the restamp runs after the commit has been staged')

    def test_the_publisher_records_the_restamp_step(self):
        self.assertIn('--step merge_log_last_writer', self.publisher)


if __name__ == '__main__':
    unittest.main()
