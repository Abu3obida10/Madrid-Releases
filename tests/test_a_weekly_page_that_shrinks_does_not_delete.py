"""A fixture that falls off the weekly page is carried, not deleted.

Owner 2026-12-15 (parent 20:59 Cairo): `match_center.json` stopped publishing at 18:28:40Z because the centre's own
push was refused three times. Measured on run n3496 (18:57Z):

    content guard: this commit removes 2 key(s) that origin/main carries, in 1 file(s)
      pipeline/elgoal_weekly.json (rows:rows): {'base_rows': 97, 'local_rows': 95, 'missing_rows': 2}
        missing row#95
        missing row#96

The two rows were the Chelsea v Aston Villa and Athletic v Betis fixtures of 2026-12-21 - fixtures in the future, not
fixtures that finished. A weekly page that stops listing them has not cancelled them; the snapshot simply became a
narrower copy of the record it was meant to keep.

So a row the previous snapshot carried and the page no longer states is CARRIED: same values, `carried: true` and the
reason on the row. Nothing is invented and nothing is deleted, and the next read that states the fixture again simply
matches it.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import fetch_elgoal_weekly as F  # noqa: E402

ROW_A = {'date': [2026, 12, 20], 'cairo_time': '20:00', 'home_ar': 'الأهلي', 'away_ar': 'الزمالك',
         'competition_ar': 'الدوري المصري', 'channel_ar': 'أون سبورت', 'commentator_ar': 'مدحت شلبي',
         'date_source': 'page_heading'}
ROW_B = {'date': [2026, 12, 21], 'cairo_time': '22:00', 'home_ar': 'تشيلسي', 'away_ar': 'أستون فيلا',
         'competition_ar': 'الدوري الإنجليزي الممتاز', 'channel_ar': 'يُعلن قريباً',
         'commentator_ar': 'يُعلن قبل المباراة بيوم', 'date_source': 'page_heading'}


class APageThatShrinksDoesNotDelete(unittest.TestCase):
    def build(self, page_rows, previous_rows):
        import elgoal_weekly
        original = elgoal_weekly.parse_page
        elgoal_weekly.parse_page = lambda html: [dict(r) for r in page_rows]
        try:
            return F.build_doc('<html></html>', previous={'rows': [dict(r) for r in previous_rows]},
                               at='2026-12-15T19:00:00Z')
        finally:
            elgoal_weekly.parse_page = original

    def test_a_row_the_page_dropped_is_carried_with_its_reason(self):
        doc = self.build([ROW_A], [ROW_A, ROW_B])
        self.assertEqual(len(doc['rows']), 2, 'the fixture the page stopped listing is still in the snapshot')
        carried = [r for r in doc['rows'] if r.get('carried')]
        self.assertEqual(len(carried), 1)
        self.assertEqual(carried[0]['home_ar'], 'تشيلسي')
        self.assertEqual(carried[0]['cairo_time'], '22:00', 'the row is the last thing the page said, word for word')
        self.assertIn('no longer lists', carried[0]['carried_reason'])
        self.assertEqual(doc['carried_rows'], 1)

    def test_a_row_the_page_still_lists_is_not_carried(self):
        doc = self.build([ROW_A], [ROW_A])
        self.assertEqual(len(doc['rows']), 1)
        self.assertEqual(doc['carried_rows'], 0)
        self.assertNotIn('carried', doc['rows'][0])

    def test_a_new_row_on_the_page_is_added_beside_the_carried_one(self):
        row_c = dict(ROW_A, home_ar='بيراميدز', away_ar='المصري')
        doc = self.build([ROW_A, row_c], [ROW_A, ROW_B])
        self.assertEqual(len(doc['rows']), 3)
        self.assertEqual(doc['carried_rows'], 1)

    def test_the_first_fetch_has_nothing_to_carry(self):
        doc = self.build([ROW_A], [])
        self.assertEqual(len(doc['rows']), 1)
        self.assertEqual(doc['carried_rows'], 0)


if __name__ == '__main__':
    unittest.main()
