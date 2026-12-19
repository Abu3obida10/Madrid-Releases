#!/usr/bin/env python3
"""A page that carries no commentator block is not a page that has not announced one.

2026-12-19 (parent 03:19): nine rows in the fill carried `source_page_has_no_field` and the centre still said
`not_published_yet`. The state could not reach the row at all: `merge_channel_fill.py` raises on a state it does not
name, and `source_page_has_no_field` was not in COMMENTATOR_STATES. An unlisted state is refused loudly, which is
right - but a word the fill is allowed to write has to be named here, and it has to reach the row.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import merge_channel_fill as M


class APageWithNoFieldIsItsOwnState(unittest.TestCase):
    def test_the_word_is_named(self):
        self.assertIn('source_page_has_no_field', M.COMMENTATOR_STATES)

    def test_it_reaches_the_row_and_does_not_raise(self):
        row = {'match_key': 'k', 'commentator_ar': None, 'pairs': [],
               'commentator_state': 'not_published_yet'}
        fill = {'match_key': 'k', 'read_at': '2026-12-18T23:16:02Z',
                'commentator_state': 'source_page_has_no_field', 'state': None,
                'reason': 'page_without_commentator_block',
                'page_url': 'https://www.ysscores.com/ar/match/5837014/x',
                'read_evidence': {'blocks_count': 5, 'has_commentator_field': False, 'has_channel_field': False}}
        wrote = M.merge_commentator_fill_row(row, fill)
        self.assertIn('source_page_has_no_field', wrote)
        self.assertEqual(row['commentator_state'], 'source_page_has_no_field')
        self.assertTrue(row.get('commentator_read_at_utc'))

    def test_an_unknown_state_still_raises(self):
        row = {'match_key': 'k', 'pairs': []}
        with self.assertRaises(ValueError):
            M.merge_commentator_fill_row(row, {'match_key': 'k', 'commentator_state': 'made_up_state'})


if __name__ == '__main__':
    unittest.main()
