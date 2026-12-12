"""A fixture with no kickoff time says `no_kickoff`, not `not_probed`.

Owner 2026-12-12 (parent): `not_probed` says "we did not ask" while the truth on a fixture the centre lists with no
kickoff is "there is no time to ask on". Measured on the served tree at `736eeb8c7`: 14 of the 460 `not_started`
rows carry no `kickoff_utc`, and 9 of them carried `venue: not_probed` - all 9 with no kickoff.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_match_details_feed as F  # noqa: E402


class NoKickoffIsAReason(unittest.TestCase):
    def test_every_not_probed_field_is_renamed_on_a_row_with_no_kickoff(self):
        doc = {'kickoff_utc': None, 'absent': {'venue': 'not_probed', 'referee': 'not_probed'}}
        self.assertEqual(F.name_the_no_kickoff_reason(doc), 2)
        self.assertEqual(doc['absent'], {'venue': 'no_kickoff', 'referee': 'no_kickoff'})

    def test_the_word_NA_is_a_missing_kickoff_too(self):
        doc = {'kickoff_utc': 'NA', 'absent': {'venue': 'not_probed'}}
        self.assertEqual(F.name_the_no_kickoff_reason(doc), 1)

    def test_a_row_with_a_kickoff_is_not_touched(self):
        doc = {'kickoff_utc': '2026-12-13T19:45:00Z', 'absent': {'venue': 'not_probed'}}
        self.assertEqual(F.name_the_no_kickoff_reason(doc), 0)
        self.assertEqual(doc['absent']['venue'], 'not_probed')

    def test_a_written_reason_is_not_overwritten(self):
        # not_read_this_cycle is true of a row the lane has not reached; renaming it would hide a scheduling fact
        doc = {'kickoff_utc': None, 'absent': {'venue': 'not_read_this_cycle', 'referee': 'no_source'}}
        self.assertEqual(F.name_the_no_kickoff_reason(doc), 0)
        self.assertEqual(doc['absent']['venue'], 'not_read_this_cycle')

    def test_no_absent_block_is_not_an_error(self):
        self.assertEqual(F.name_the_no_kickoff_reason({'kickoff_utc': None}), 0)

    def test_the_token_is_bucketed_as_unknown_and_not_as_the_sources_answer(self):
        self.assertEqual(F.reason_bucket('no_kickoff', 'venue'), 'unknown')


if __name__ == '__main__':
    unittest.main()
