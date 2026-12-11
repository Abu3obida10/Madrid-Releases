"""A block with no value and no reason says `unrecorded` rather than nothing.

433 of 1446 published documents carried no coach and no `absent` entry for it. A field that is missing with nothing
said about it reads as a field that is present and empty, and a coverage number built on it is a guess wearing a count.
`unrecorded` names the defect; it does not invent a cause.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import build_match_details_feed as b  # noqa: E402


class AMissingBlockSaysWhy(unittest.TestCase):
    def test_a_block_with_no_value_and_no_reason_is_named(self):
        doc = {'home_ar': 'أ', 'away_ar': 'ب'}
        named = b.say_why_a_block_is_missing(doc)
        self.assertGreater(named, 0)
        self.assertIn('unrecorded', doc['absent']['coaches'])

    def test_a_reason_already_written_stands(self):
        doc = {'absent': {'coaches': 'not_probed'}}
        b.say_why_a_block_is_missing(doc)
        self.assertEqual(doc['absent']['coaches'], 'not_probed')

    def test_a_block_with_a_value_gets_no_reason(self):
        doc = {'coaches': {'home': {'name_ar': 'x'}}, 'absent': {}}
        b.say_why_a_block_is_missing(doc)
        self.assertNotIn('coaches', doc['absent'])


if __name__ == '__main__':
    unittest.main()
