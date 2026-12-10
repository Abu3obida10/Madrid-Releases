"""The fold does not touch the article, or a name loses its first syllable.

`ar.fold(..., strip_after=r'^(ال)')` runs the strip after the letters are folded, and أ/إ/آ all fold to ا. So any
name that begins with أل, إل or آل lost its first two letters: on the 2026-12-10 published data `ألبرتو موليرو`
came out `برتوموليرو` and `أليكس روبرتسون` came out `يكسروبرتسون` - 116 of the 4007 Arabic strings the player-name
table reads. A key that drops the front of a name is a key that merges two different people.

Stripping the plain-alef article instead is still wrong on this table: it holds `البرازيل` (article) beside
`البيرتو مورينو` (a name whose first syllable is ال), and it split `أليكس` from `اليكس`. No string rule separates
them, so the article is left alone and two spellings of one name still meet.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_player_names_ar as B  # noqa: E402


class TheArticleIsThePlainAlef(unittest.TestCase):
    def test_a_name_that_starts_with_a_hamza_keeps_its_first_syllable(self):
        self.assertEqual(B.norm_ar('آلته فورشتراي'), 'التهفورشتراي')
        self.assertEqual(B.norm_ar('ألبرتو موليرو'), 'البرتوموليرو')
        self.assertEqual(B.norm_ar('إليا ماندنجي'), 'الياماندنجي')

    def test_the_article_is_left_on_because_this_table_holds_names_that_start_with_it(self):
        self.assertEqual(B.norm_ar('الأهلي'), 'الاهلي')
        self.assertEqual(B.norm_ar('البيرتو مورينو'), 'البيرتومورينو')

    def test_a_hamza_name_and_its_plain_alef_spelling_are_the_same_name(self):
        self.assertEqual(B.norm_ar('أليكس روبرتسون'), B.norm_ar('اليكس روبرتسون'))

    def test_two_different_names_are_not_merged_by_the_strip(self):
        # the old fold made both of these 'برتوموليرو'
        self.assertNotEqual(B.norm_ar('ألبرتو موليرو'), B.norm_ar('برتو موليرو'))

    def test_empty_and_whitespace_do_not_raise(self):
        for value in ('', '   ', None):
            self.assertIsInstance(B.norm_ar(value), str)


if __name__ == '__main__':
    unittest.main()
