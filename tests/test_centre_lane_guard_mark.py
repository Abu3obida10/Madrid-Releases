"""The row guard's mark reaches the centre, which is the file a reader counts it in.

Owner 2026-12-09 (parent 09:00): a mark that only exists in live_ticks.json is the lane's own note. The centre is
where "how much of what the screen shows was held rather than read" is answered, so the mark is copied there
unchanged - and a row the guard never touched must not grow one.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))

import build_match_center as centre  # noqa: E402


class TheCentreCarriesTheMark(unittest.TestCase):
    def test_a_held_lane_row_publishes_its_mark(self):
        rec = {}
        lv = {'status': 'FT', 'lane_guard': {'held': 'identical_content', 'values_read_at': '2026-12-09T05:00:00Z'}}
        centre.apply_live(rec, lv, None)
        self.assertEqual(rec['lane_guard']['held'], 'identical_content')
        self.assertEqual(rec['lane_guard']['values_read_at'], '2026-12-09T05:00:00Z')

    def test_a_row_with_no_mark_gets_none_invented(self):
        rec = {}
        centre.apply_live(rec, {'status': 'FT'}, None)
        self.assertNotIn('lane_guard', rec)

    def test_the_mark_is_a_copy_not_a_reference_to_the_lane_row(self):
        mark = {'held': 'terminal_reopened', 'values_read_at': 'T1'}
        lv = {'status': 'FT', 'lane_guard': mark}
        rec = {}
        centre.apply_live(rec, lv, None)
        rec['lane_guard']['held'] = 'changed'
        self.assertEqual(mark['held'], 'terminal_reopened')


if __name__ == '__main__':
    unittest.main()
