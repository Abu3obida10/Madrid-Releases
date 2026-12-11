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

    def test_a_cycle_that_wrote_nothing_is_not_judged(self):
        self.assertEqual([], guard.check({'last_attempt': {'outcome': 'no_change'}}, [], None))


if __name__ == '__main__':
    unittest.main()
