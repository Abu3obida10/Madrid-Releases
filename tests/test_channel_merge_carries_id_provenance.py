"""A rewrite carries the id's provenance forward with the id.

Owner 2026-12-09: running `channel_merge.py --write` over the published file dropped `channel_id_source` and
`channel_id_previous` from five «تطبيق ثمانية» broadcast rows while the id itself stayed `thmanyahapp`. The row was
rebuilt from its sources and the carry-forward list named four fields that did not include these two, so the record
of how the id was decided disappeared and the id looked like it had always been there.

The rule the carry follows: the fields are filed under the row's channel_id, so an id that did not change finds its
own previous values and keeps them, and an id that did change finds nothing under the new key - the merge's own
fresh source wins.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import channel_merge as C  # noqa: E402


class TheCarryKeepsTheIdProvenance(unittest.TestCase):
    def test_the_id_provenance_is_one_of_the_carried_fields(self):
        row = {'platform': 'Thmanyah', 'channel_id_source': 'channel_merge.py: exact registry name',
               'channel_id_previous': 'thmanyah'}
        self.assertEqual(C.carried_fields(row), {
            'platform': 'Thmanyah',
            'channel_id_source': 'channel_merge.py: exact registry name',
            'channel_id_previous': 'thmanyah'})

    def test_an_empty_value_is_not_carried(self):
        self.assertEqual(C.carried_fields({'channel_id_source': '', 'channel_id_previous': None}), {})

    def test_a_changed_id_finds_no_carry(self):
        before = C.row_key('2026-11-29|12:30|ys:1|ys:2', {'channel_id': 'thmanyahapp'})
        after = C.row_key('2026-11-29|12:30|ys:1|ys:2', {'channel_id': 'thmanyah'})
        self.assertNotEqual(before, after)

    def test_the_key_is_the_id_not_the_display_name(self):
        a = C.row_key('k', {'channel_id': 'thmanyahapp', 'channel': 'تطبيق ثمانية'})
        b = C.row_key('k', {'channel_id': 'thmanyahapp', 'channel': 'اسم تاني'})
        self.assertEqual(a, b)


if __name__ == '__main__':
    unittest.main()
