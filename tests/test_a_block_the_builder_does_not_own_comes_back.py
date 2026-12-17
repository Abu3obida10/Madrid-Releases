"""A block this builder does not own comes back from the published copy.

Owner 2026-12-17 (parent 09:44 Cairo). `refresh-match-details` #642 built three documents without a block the
published copy still carried - `goals_stale_dropped` on one, `stopped` on two - and `guard_content_not_lost.py`
refused the push. The guard was right: a key left the file with nothing saying it went, and a `removed:` line would
have turned the refusal into permission. The lane rebuilds files it does not wholly own, so it returns the fields
it does not write as it found them.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, 'scripts'))

import build_match_details_feed as feed  # noqa: E402


class ABlockTheBuilderDoesNotOwn(unittest.TestCase):
    def test_a_stop_block_the_build_did_not_write_comes_back_unchanged(self):
        prior = {'stopped': {'fields': ['teams.away.next_match.is_home'], 'reason': 'held on the last version'}}
        doc = {'match_key': 'k', 'score': {'home': 1, 'away': 0}}
        carried = feed.carry_state_blocks(doc, prior)
        self.assertEqual(carried, ['stopped'])
        self.assertEqual(doc['stopped'], prior['stopped'])

    def test_a_goals_marker_the_build_did_not_write_comes_back(self):
        prior = {'goals_stale_dropped': {'expected': {'home': 2, 'away': 2}, 'found': {'home': 1, 'away': 2}}}
        doc = {'match_key': 'k'}
        carried = feed.carry_state_blocks(doc, prior)
        self.assertEqual(carried, ['goals_stale_dropped'])
        self.assertEqual(doc['goals_stale_dropped'], prior['goals_stale_dropped'])

    def test_a_block_the_build_did_write_is_not_overwritten(self):
        prior = {'stopped': {'fields': ['old']}, 'goals_stale_dropped': {'expected': 1}}
        doc = {'stopped': {'fields': ['new']}, 'goals_stale_dropped': {'expected': 2}}
        carried = feed.carry_state_blocks(doc, prior)
        self.assertEqual(carried, [])
        self.assertEqual(doc['stopped'], {'fields': ['new']})
        self.assertEqual(doc['goals_stale_dropped'], {'expected': 2})

    def test_no_published_copy_carries_nothing(self):
        doc = {'match_key': 'k'}
        self.assertEqual(feed.carry_state_blocks(doc, None), [])
        self.assertNotIn('stopped', doc)
        self.assertNotIn('goals_stale_dropped', doc)


if __name__ == '__main__':
    unittest.main()
