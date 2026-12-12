"""A fixture the centre dropped out of scope leaves the details tree, with its file and its index row.

Owner 2026-12-12 (parent): a fixture the centre does not carry is never read again, so its document freezes. One of
them was publishing 0-1 from a read on 2026-12-07 while the game states 2-0. A labelled row with a wrong score inside
it is worse than no row: the screen reads the value, not the label. All 257 index rows with no centre row are in
`data/scope_dropped.json` - the centre took the decision and the details tree never read the record.
"""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_match_details_feed as F  # noqa: E402


class TheScopeDroppedListDecides(unittest.TestCase):
    def test_a_dropped_fixture_loses_its_document_its_row_and_its_file(self):
        with tempfile.TemporaryDirectory() as d:
            open(os.path.join(d, 'a.json'), 'w').write('{}')
            docs = {'k': {'match_key': 'k'}, 'other': {'match_key': 'other'}}
            rows = {'k': {'file': 'match_details/a.json'}, 'other': {'file': 'match_details/b.json'}}
            dropped = F.drop_documents_out_of_scope(docs, rows, {'k'}, d)
            self.assertEqual(dropped, ['k'])
            self.assertEqual(list(docs), ['other'])
            self.assertEqual(list(rows), ['other'])
            self.assertFalse(os.path.exists(os.path.join(d, 'a.json')))

    def test_a_key_not_in_the_list_is_never_removed(self):
        # the Al Ahly / Real Madrid / Manchester exception is applied before the drop, so those keys are not in the
        # file - and this function must not invent a removal for them
        docs = {'keep': {'match_key': 'keep'}}
        rows = {'keep': {'file': 'match_details/keep.json'}}
        self.assertEqual(F.drop_documents_out_of_scope(docs, rows, {'other'}, '/tmp'), [])
        self.assertEqual(list(docs), ['keep'])
        self.assertEqual(list(rows), ['keep'])

    def test_an_empty_list_removes_nothing(self):
        docs = {'k': {}}
        self.assertEqual(F.drop_documents_out_of_scope(docs, {}, set(), '/tmp'), [])
        self.assertEqual(list(docs), ['k'])

    def test_a_carried_row_with_no_document_is_dropped_too(self):
        rows = {'k': {'file': None}}
        self.assertEqual(F.drop_documents_out_of_scope({}, rows, {'k'}, '/tmp'), ['k'])
        self.assertEqual(rows, {})

    def test_the_published_list_holds_the_keys_it_is_read_for(self):
        keys = F.scope_dropped_keys()
        self.assertTrue(keys, 'scope_dropped.json is unreadable or empty; the guard would pass without a list')
        self.assertIn('2026-11-30|16:00|ys:1925|ys:9752', keys)


if __name__ == '__main__':
    unittest.main()
