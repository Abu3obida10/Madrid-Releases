import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import refresh_channels as R

PAST = {'kickoff_utc': '2020-01-01T10:00:00Z', 'pairs': [], 'broadcasts': []}
AHEAD = {'kickoff_utc': '2099-01-01T10:00:00Z', 'pairs': [], 'broadcasts': []}


class NotYetIsAClaimAboutTheFuture(unittest.TestCase):
    """Owner 2026-12-10 (parent): 48 finished matches in match_channels.json carried `channel_state: not_yet`,
    and the centre published those same matches with no channel and no reason, so the screen showed an empty
    channel slot with nothing explaining it. "Not yet" describes a future kickoff; on a fixture that has already
    started, "nobody has said yet" is `not_checked` - the distinction combined_table_build.py:747 draws between
    not_yet_published and not_checked."""

    def test_a_past_kickoff_is_not_checked_not_not_yet(self):
        self.assertEqual(R.channel_state_of(PAST), 'not_checked')

    def test_a_fixture_still_ahead_is_not_yet(self):
        self.assertEqual(R.channel_state_of(AHEAD), 'not_yet')

    def test_a_row_with_no_readable_kickoff_keeps_not_yet(self):
        """Nothing says this fixture started, so nothing may say it did."""
        self.assertEqual(R.channel_state_of({'pairs': [], 'broadcasts': []}), 'not_yet')

    def test_a_named_channel_still_wins_over_the_clock(self):
        row = dict(PAST, broadcasts=[{'channel': 'بي إن سبورت 1'}])
        self.assertEqual(R.channel_state_of(row), 'announced')

    def test_a_source_that_named_none_still_wins_over_the_clock(self):
        row = dict(PAST, channel_none_source='https://example.invalid/page')
        self.assertEqual(R.channel_state_of(row), 'none')

    def test_the_rule_the_file_carries_names_the_fourth_state(self):
        self.assertIn('not_checked', R.CHANNEL_STATE_RULE)
        self.assertIn('never written on a fixture that has already started', R.CHANNEL_STATE_RULE)


if __name__ == '__main__':
    unittest.main()
