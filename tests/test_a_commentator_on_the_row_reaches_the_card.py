"""A name the row already holds, in `commentators[]`, must reach the card field the screen reads.

Owner 2026-12-12 (parent): «حالة بتقول "اتعلن" ومفيش اسم على الصف = نفس العيلة بالحرف. ودي اللي بتوصل الشاشة:
معلق متوقع ومفيش اسم.»

Measured on the served centre at tip 6003edec (806 rows): 6 rows said `commentator_state: announced` and published
no `commentator_ar`, and every one of them carried the name in `commentators[]` with the page and the read time
beside it.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import build_match_center as B

URL = 'https://www.ysscores.com/ar/match/5795558/Crystal-Palace-vs-Manchester-United'


def entry(name, channel_ar='بي إن سبورت 1', url=URL, when='2026-12-11T15:36:19Z'):
    e = {'channel_ar': channel_ar, 'commentator_ar': name, 'source_url': url, 'read_at': when}
    return {k: v for k, v in e.items() if v}


class TheNameOnTheRowReachesTheCard(unittest.TestCase):
    def test_one_witnessed_name_fills_the_card(self):
        rec = {'commentators': [entry('خليل البلوشي'), entry('خليل البلوشي', channel_ar=None)]}
        self.assertEqual(B.fill_commentator_from_pairs(rec), 1)
        self.assertEqual(rec['commentator_ar'], 'خليل البلوشي')
        self.assertEqual(rec['commentator_provenance']['source_url'], URL)
        self.assertEqual(rec['commentator_provenance']['read_at_utc'], '2026-12-11T15:36:19Z')

    def test_the_state_that_said_announced_goes_with_the_fill(self):
        rec = {'commentators': [entry('علي محمد علي')], 'commentator_ar_absent': 'not_announced_yet',
               'commentator_absent_reason': 'page_has_no_broadcast_block'}
        B.fill_commentator_from_pairs(rec)
        self.assertNotIn('commentator_ar_absent', rec)
        self.assertNotIn('commentator_absent_reason', rec)

    def test_two_men_are_not_guessed_between(self):
        rec = {'commentators': [entry('عامر عبدالله', channel_ar=None),
                                entry('مشاري القرني', channel_ar='منصة شاشا')]}
        self.assertEqual(B.fill_commentator_from_pairs(rec), 0)
        self.assertNotIn('commentator_ar', rec)

    def test_a_name_with_no_page_or_no_read_time_is_not_a_name_this_file_carries(self):
        rec = {'commentators': [entry('حازم عبدالسلام', url=None)]}
        self.assertEqual(B.fill_commentator_from_pairs(rec), 0)
        rec = {'commentators': [entry('حازم عبدالسلام', when=None)]}
        self.assertEqual(B.fill_commentator_from_pairs(rec), 0)
        rec = {'commentators': [entry('حازم عبدالسلام', when='not a time')]}
        self.assertEqual(B.fill_commentator_from_pairs(rec), 0)

    def test_a_card_that_already_names_a_commentator_is_untouched(self):
        rec = {'commentator_ar': 'حكم آخر', 'commentators': [entry('خليل البلوشي')]}
        self.assertEqual(B.fill_commentator_from_pairs(rec), 0)
        self.assertEqual(rec['commentator_ar'], 'حكم آخر')

    def test_a_row_with_no_pairs_is_untouched(self):
        self.assertEqual(B.fill_commentator_from_pairs({}), 0)


if __name__ == '__main__':
    unittest.main()
