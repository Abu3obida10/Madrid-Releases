"""The merge log and the file it describes go into one commit, or neither does."""
import unittest

from scripts import log_and_file_ship_together as guard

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

    def test_a_cycle_that_wrote_nothing_is_not_judged(self):
        self.assertEqual([], guard.check({'last_attempt': {'outcome': 'no_change'}}, [], None))


if __name__ == '__main__':
    unittest.main()
