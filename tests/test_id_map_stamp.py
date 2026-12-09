"""The id map's generated_at is the time the file was written, not the time of the last unrelated change.

The resolver wrote the field once; the builder that replaced the file's ids on every cycle left it alone, so the map
said 2026-12-07 while its contents were seconds old, and six readers took that stamp as the file's age.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import build_match_details_feed as B


class IdMapStamp(unittest.TestCase):
    def setUp(self):
        self.doc = {'schema': 'fotmob-match-ids/1', 'generated_at': '2026-12-07T23:31:47Z',
                    'rule': 'proved against the page', 'ids': {'old': {'fotmob_id': '1'}}}

    def test_the_stamp_is_the_write_that_made_the_file(self):
        out = B.id_map_written(self.doc, {'k': {'fotmob_id': '2'}}, 0, 2, stamp='2026-12-09T13:53:42Z')
        self.assertEqual('2026-12-09T13:53:42Z', out['generated_at'])
        self.assertEqual({'k': {'fotmob_id': '2'}}, out['ids'])

    def test_resolved_by_build_keeps_its_shape_and_the_same_stamp(self):
        out = B.id_map_written(self.doc, {}, 3, 1, stamp='2026-12-09T13:53:42Z')
        self.assertEqual({'count', 'filled_from_fixes', 'at_utc', 'rule'}, set(out['resolved_by_build']))
        self.assertEqual(3, out['resolved_by_build']['count'])
        self.assertEqual(1, out['resolved_by_build']['filled_from_fixes'])
        self.assertEqual(out['generated_at'], out['resolved_by_build']['at_utc'])

    def test_everything_else_on_the_document_survives(self):
        out = B.id_map_written(self.doc, {}, 0, 1, stamp='2026-12-09T13:53:42Z')
        self.assertEqual('fotmob-match-ids/1', out['schema'])
        self.assertEqual('proved against the page', out['rule'])

    def test_the_document_passed_in_is_not_mutated(self):
        B.id_map_written(self.doc, {}, 0, 1, stamp='2026-12-09T13:53:42Z')
        self.assertEqual('2026-12-07T23:31:47Z', self.doc['generated_at'])

    def test_with_no_stamp_given_it_states_the_moment_of_the_call(self):
        out = B.id_map_written({'generated_at': '2026-12-07T23:31:47Z'}, {}, 0, 1)
        self.assertNotEqual('2026-12-07T23:31:47Z', out['generated_at'])
        self.assertRegex(out['generated_at'], r'^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$')


if __name__ == '__main__':
    unittest.main()
