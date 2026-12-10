"""An empty head-to-head block says why it is empty, in one sentence, and never in two.

`matches: []` beside nothing else reads as "there are meetings and the build failed to print them". Three facts are
different: the clubs have never met; the source states meetings that name only one side; the source counts finished
meetings this build could not read a row from. A block that already carries a sentence keeps it, and a block carrying
two is cut back to one, because two sentences for one empty list can contradict each other.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'scripts'))
import build_match_details_feed as b  # noqa: E402


class EmptyH2HSaysWhy(unittest.TestCase):
    def test_a_block_that_already_explains_itself_is_untouched(self):
        h = {'matches': [], 'state': 'no_rows', 'no_meetings_ar': 'مفيش مواجهات سابقة'}
        self.assertEqual(b.h2h_block_stated(dict(h)), h)

    def test_no_meetings_at_all(self):
        out = b.h2h_block_stated({'matches': [], 'finished_matches': 0, 'source': 'match_h2h.json'})
        self.assertEqual(out['state'], 'no_rows')
        self.assertEqual(out['no_meetings_ar'], 'مفيش مواجهات سابقة')
        self.assertNotIn('reason_ar', out)

    def test_rows_the_source_states_with_one_side(self):
        out = b.h2h_block_stated({'matches': [], 'unreadable_rows': 10})
        self.assertEqual(out['state'], 'rows_unreadable')
        self.assertIn('10', out['reason_ar'])
        self.assertNotIn('no_meetings_ar', out)

    def test_a_count_with_no_published_row_is_not_called_no_meetings(self):
        out = b.h2h_block_stated({'matches': [], 'finished_matches': 4, 'source': 'match_h2h.json'})
        self.assertEqual(out['state'], 'not_read')
        self.assertIn('4', out['reason_ar'])
        self.assertNotIn('مفيش مواجهات', out['reason_ar'])

    def test_two_sentences_for_one_empty_list_are_cut_to_one(self):
        h = {'matches': [], 'state': 'no_rows', 'no_meetings_ar': 'مفيش مواجهات سابقة',
             'reason_ar': 'المصدر بيقول فيه 1 مواجهة سابقة'}
        out = b.h2h_block_stated(dict(h))
        self.assertIn('no_meetings_ar', out)
        self.assertNotIn('reason_ar', out)

    def test_the_sentence_this_lane_already_writes_is_not_doubled(self):
        h = {'matches': [], 'unreadable_rows': 2,
             'unreadable_reason': '2 meeting(s) name only one side in the source, so they are not printed'}
        out = b.h2h_block_stated(dict(h))
        self.assertIn('unreadable_reason', out)
        self.assertNotIn('reason_ar', out)
        self.assertNotIn('no_meetings_ar', out)

    def test_a_block_with_rows_is_untouched(self):
        h = {'matches': [{'utc': '2026-01-01'}]}
        self.assertEqual(b.h2h_block_stated(dict(h)), h)

    def test_no_block_at_all_is_untouched(self):
        self.assertIsNone(b.h2h_block_stated(None))


if __name__ == '__main__':
    unittest.main()
