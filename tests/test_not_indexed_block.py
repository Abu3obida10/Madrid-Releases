#!/usr/bin/env python3
"""A fixture the centre carries and the index does not is a stated fact, not a silence.

Owner 2026-12-08 (parent): the index is the file a consumer enumerates the population from. Before this block a
consumer could only find the unindexed fixtures by diffing the index against match_center.json, and even then it
could not tell "nothing has been read for this fixture" from "the build dropped it".
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

import build_match_details_feed as b  # noqa: E402

CENTRE = [{'match_key': 'k1'}, {'match_key': 'k2'}, {'match_key': 'k3'}, {'match_key': 'k4'}]
REASON = 'no source page has been read for this fixture'


class NotIndexed(unittest.TestCase):
    def test_every_centre_key_the_index_does_not_carry_is_named_with_its_reason(self):
        block = b.not_indexed_block(CENTRE, {'k1': {}, 'k3': {}}, {})
        self.assertEqual(block['count'], 2)
        self.assertEqual(block['reasons'][REASON], ['k2', 'k4'])

    def test_a_held_fixture_is_not_named_twice(self):
        # held already carries its own reason, so the same fixture is not repeated under a reason that is not its own
        block = b.not_indexed_block(CENTRE, {'k1': {}}, {'k2': {'reason': 'no kickoff'}})
        self.assertEqual(block['count'], 2)
        self.assertEqual(block['reasons'][REASON], ['k3', 'k4'])

    def test_an_index_that_carries_the_whole_centre_says_zero_and_invents_no_reason(self):
        block = b.not_indexed_block(CENTRE, {k['match_key']: {} for k in CENTRE}, {})
        self.assertEqual(block['count'], 0)
        self.assertEqual(block['reasons'], {})

    def test_an_empty_centre_is_zero_rather_than_an_error(self):
        block = b.not_indexed_block([], {}, {})
        self.assertEqual(block, {'count': 0, 'reasons': {}})


if __name__ == '__main__':
    unittest.main()
