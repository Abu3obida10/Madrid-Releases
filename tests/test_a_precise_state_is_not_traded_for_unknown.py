#!/usr/bin/env python3
"""A row that carries `source_page_has_no_field` does not come out of the rebuild saying `unknown`.

2026-12-19 (parent 06:23): run 608's own log at 04:16:39Z - "before absent=38 announced=455 not_announced_yet=193
not_listed=41 not_published_yet=3 source_page_has_no_field=9 unknown=641 | after announced=451 not_announced_yet=197
not_listed=41 not_published_yet=3 unknown=688". Nine rows carried the word and none came out with it: the derived
state was `unknown` and the carried word was not in the list of precise words kept over it, so the rebuild changed
the row back to the vague one and the lane found nothing to publish.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import channel_merge as M


class APreciseStateIsNotTradedForUnknown(unittest.TestCase):
    def _rows(self):
        return [{'match_key': 'k', 'commentator_state': 'source_page_has_no_field', 'commentator_ar': None}]

    def test_the_word_survives_the_rebuild(self):
        rows = self._rows()
        M.write_commentator_state(rows, reads={}, commentator_reads={})
        self.assertEqual(rows[0]['commentator_state'], 'source_page_has_no_field')

    def test_a_name_still_wins(self):
        rows = [{'match_key': 'k', 'commentator_state': 'source_page_has_no_field',
                 'commentator_ar': 'عصام الشوالي', 'commentator_source': 'commentators lane'}]
        M.write_commentator_state(rows, reads={}, commentator_reads={})
        self.assertEqual(rows[0]['commentator_state'], 'announced')


if __name__ == '__main__':
    unittest.main()
