"""A stop names a value the previous file published, never the build's own record of an absence.

`note_nested` and `note_dropped` stop a row for a published path that went missing. A block records why one of its
keys is not published by writing `<key>_absent` beside where the key would be, and the row carries `no_read_reason`
for a fixture nothing was read for. The next build does not write those again, so the path is gone, and the stop
counts the build's own words as a value a page had stated.

Measured on the served set at 2026-12-10T09:25:51Z: 276 stopped documents, 175 of them naming a reason as a lost
field, 229 names all `next_match_absent`, and 149 documents where the reason was the only name - those rows were
frozen on an old copy because their own record of a drop went missing.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import build_match_details_feed as b  # noqa: E402


class AReasonIsNotAValue(unittest.TestCase):
    def test_a_block_marker_is_a_reason(self):
        for path in ('teams.home.next_match_absent', 'venue.name_ar_absent',
                     'h2h.matches.competition_ar_absent'):
            self.assertTrue(b.is_a_reason_not_a_value(path), path)

    def test_the_row_level_reason_is_a_reason(self):
        self.assertTrue(b.is_a_reason_not_a_value('no_read_reason'))

    def test_a_value_beside_the_marker_is_a_value(self):
        for path in ('teams.home.next_match.date', 'venue.name_ar', 'no_read_reason_count', 'referee'):
            self.assertFalse(b.is_a_reason_not_a_value(path), path)

    def test_nothing_is_read_off_an_empty_path(self):
        for path in ('', None):
            self.assertFalse(b.is_a_reason_not_a_value(path), repr(path))


class TheStopRuleReadsIt(unittest.TestCase):
    def test_a_reason_in_the_stop_is_not_a_loss(self):
        self.assertFalse(b.is_loss('teams.home.next_match_absent'))
        self.assertFalse(b.is_loss('no_read_reason'))

    def test_a_real_field_is_still_a_loss(self):
        self.assertTrue(b.is_loss('teams.home.next_match.date'))
        # `form` was the second example here until 2026-12-11, when it was retired as a block whose only source is
        # excluded; a retired block is not a loss (see test_details_a_reason_written_is_a_reason_read). The point of
        # this test is a published value that went missing, so the example is a field that is still published.
        self.assertTrue(b.is_loss('venue.name_ar'))

    def test_a_reason_going_missing_does_not_stop_the_row(self):
        prev = {'match_key': 'k', 'teams': {'home': {'next_match_absent': 'kickoff_passed'}}}
        cur = {'match_key': 'k', 'teams': {'home': {}}}
        gone = b.note_nested(cur, prev)
        self.assertIn('teams.home.next_match_absent', gone)
        self.assertNotIn('teams.home.next_match_absent', (cur.get('stopped') or {}).get('fields') or [])

    def test_the_removal_is_still_recorded(self):
        prev = {'match_key': 'k', 'teams': {'home': {'next_match_absent': 'kickoff_passed'}}}
        cur = {'match_key': 'k', 'teams': {'home': {}}}
        b.note_nested(cur, prev)
        self.assertIn('teams.home.next_match_absent', (cur.get('dropped') or {}).get('fields') or [])


if __name__ == '__main__':
    unittest.main()
