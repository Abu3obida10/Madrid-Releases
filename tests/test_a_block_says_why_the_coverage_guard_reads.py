"""A block that publishes nothing says why at the block, because that is where the coverage guard reads.

Measured 2026-12-12: run #246 refused the write with
`coverage lost without a written reason {"referee": {"present": [411, 197], "rows_lost": 203}}`
while every one of those rows carried `absent['referee.country_ar'] = 'source_not_permitted:www.fotmob.com'`.
The reason was written where nothing reads it: coverage_lost() asks for `absent[<field>]`.

The block reason is written after the stop set is built, so it answers the guard without excusing a loss whose
source is allowed - that path still stops the row.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_match_details_feed as b


def prev_doc(host='www.fotmob.com'):
    return {'referee': {'name_latin': 'A Referee', 'country': 'ENG', 'country_ar': 'إنجلترا',
                        'provenance': {'name_latin': {'value_source_banned_host': host},
                                       'country': {'value_source_banned_host': host},
                                       'country_ar': {'value_source_banned_host': host}}}}


class TheBlockSaysWhy(unittest.TestCase):
    def setUp(self):
        # 2026-12-13 (parent): these cases carry a marker in the document and used to pass on it alone - the
        # marker was read as the policy. With the owner's decision (856fc1eb1) only `publish_guard.BANNED_HOSTS`
        # bans a host, so the ban is set here and each case tests the behaviour its name states: a value whose
        # source is refused comes off, a value a permitted source supplied is left exactly as it is.
        self._banned_hosts = b.publish_guard.BANNED_HOSTS
        b.publish_guard.BANNED_HOSTS = ('fotmob.com',)

    def tearDown(self):
        b.publish_guard.BANNED_HOSTS = self._banned_hosts


    def test_a_block_whose_values_are_banned_names_the_source_at_the_block(self):
        doc = {'referee': {'name_ar_absent': 'not_published'}}
        b.note_nested(doc, prev_doc(), reads=['365scores'])
        self.assertEqual(doc['absent'].get('referee'), 'source_not_permitted:www.fotmob.com')
        # the field-level reasons are still there: a reader looking either way finds the answer
        self.assertIn('referee.country_ar', doc['absent'])

    def test_a_block_whose_source_was_simply_not_read_says_so_at_the_block(self):
        prev = {'venue': {'city': 'روازون', 'country_code': 'ENG'}}
        doc = {'absent': {}}
        b.note_nested(doc, prev, reads=['365scores'])
        self.assertIn('venue', doc['absent'])
        self.assertIn('365scores', doc['absent']['venue'])

    def test_a_block_reason_does_not_excuse_a_loss_from_an_allowed_source(self):
        prev = prev_doc()
        prev['referee']['provenance'].pop('country')
        doc = {'referee': {'name_ar_absent': 'not_published'}}
        b.note_nested(doc, prev, reads=['365scores'])
        self.assertIn('referee.country', (doc.get('stopped') or {}).get('fields') or [])

    def test_a_block_that_still_publishes_a_value_gets_no_block_reason(self):
        prev = {'venue': {'city': 'روازون', 'country_code': 'ENG'}}
        doc = {'venue': {'city': 'روازون'}, 'absent': {}}
        b.note_nested(doc, prev, reads=['365scores'])
        self.assertNotIn('venue', doc['absent'])


if __name__ == '__main__':
    unittest.main()
