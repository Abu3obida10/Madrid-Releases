"""A row that carries `absence_conflicts: null` may not take the publish down.

2026-12-14: refresh-centre runs 2877 and 2878 both died in
`refuse_an_absence_that_contradicts_the_attempt_record` with
`AttributeError: 'NoneType' object has no attribute 'append'` - `setdefault` returns the value that is stored, and a
row carrying `absence_conflicts: null` stores None. match_center.json stood at 02:42:59Z behind it.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_match_center as centre  # noqa: E402


def row(**kw):
    base = {'match_key': 'k', 'stadium_ar': 'ملعب', 'referee_ar': 'حكم'}
    base.update(kw)
    return base


class ANullListDoesNotStopThePublish(unittest.TestCase):
    def test_a_row_with_null_conflicts_gets_a_list(self):
        r = row(stadium_ar='', absence_conflicts=None)
        centre.refuse_an_absence_that_contradicts_the_attempt_record([r], budget=5)
        self.assertIsInstance(r['absence_conflicts'], list)
        self.assertEqual(1, len(r['absence_conflicts']))
        self.assertEqual('stadium_ar', r['absence_conflicts'][0]['field'])

    def test_a_row_with_no_conflicts_key_gets_a_list(self):
        r = row(referee_ar='')
        centre.refuse_an_absence_that_contradicts_the_attempt_record([r], budget=5)
        self.assertEqual(['referee_ar'], [c['field'] for c in r['absence_conflicts']])

    def test_an_existing_list_is_appended_to_not_replaced(self):
        r = row(stadium_ar='', absence_conflicts=[{'field': 'earlier'}])
        centre.refuse_an_absence_that_contradicts_the_attempt_record([r], budget=5)
        self.assertEqual(['earlier', 'stadium_ar'], [c['field'] for c in r['absence_conflicts']])

    def test_a_clean_row_is_left_alone(self):
        r = row()
        centre.refuse_an_absence_that_contradicts_the_attempt_record([r], budget=5)
        self.assertNotIn('absence_conflicts', r)


if __name__ == '__main__':
    unittest.main()
