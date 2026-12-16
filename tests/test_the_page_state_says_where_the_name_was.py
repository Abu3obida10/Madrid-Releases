#!/usr/bin/env python3
"""A page state says which of three things a read came back with, and the same page is one page.

Owner 2026-12-14 14:47 Cairo (parent): أتالانتا × جنوى carried `commentator_page_state: page_read_no_name` - "the
page was read and printed nobody" - while its page printed «أحمد خير» in the «القنوات الناقلة والمعلقين» table. Two
defects in one field:

  * the page the name came off was `/ar/match/5749780/x` and the row's page is
    `/ar/match/5749780/Atalanta-BC-vs-Genoa-CFC`. The two were compared as strings, so one page read as two, and
    the branch that says "another page's read" published "printed nobody".
  * one word covered both a page with no name anywhere and a page whose name sits in a table instead of a
    `match-info-item` block. The owner asked for three: `page_read_no_name`, `page_read_name_in_table`,
    `page_read_name_in_block`.

The article is the third thing this file holds: «أحمد خير» and «أحمد الخير» are one man, and `person_name.same_name`
already says so as a declared rule rather than an exception at a call site. The test is here so nobody re-learns it.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_match_center as m  # noqa: E402
import commentator_absence as a  # noqa: E402
import person_name  # noqa: E402

YS_SLUG = 'https://www.ysscores.com/ar/match/5749780/Atalanta-BC-vs-Genoa-CFC'
YS_PLACEHOLDER = 'https://www.ysscores.com/ar/match/5749780/x'
OTHER = 'https://www.ysscores.com/ar/match/6532339/Crystal-Palace-vs-Somebody'


def a_named_row(**kw):
    rec = {'match_key': '2026-12-14|17:30|ys:8524|ys:10233', 'commentator_ar': 'أحمد الخير',
           'commentator_state': 'announced', 'commentator_page_url': YS_SLUG,
           'commentator_read_at_utc': '2026-12-14T03:01:10Z',
           'commentator_provenance': {'source_url': YS_PLACEHOLDER, 'read_at_utc': '2026-12-14T03:01:10Z'}}
    rec.update(kw)
    return rec


class TheSamePageIsOnePage(unittest.TestCase):
    def test_a_slug_and_a_placeholder_are_one_page(self):
        self.assertTrue(a.same_page(YS_SLUG, YS_PLACEHOLDER))

    def test_two_fixtures_are_two_pages(self):
        self.assertFalse(a.same_page(YS_SLUG, OTHER))

    def test_an_empty_side_is_not_a_page(self):
        self.assertFalse(a.same_page(YS_SLUG, None))


class TheStateSaysWhereTheNameSat(unittest.TestCase):
    def test_a_name_read_off_the_rows_own_page_is_not_published_as_nobody(self):
        rec = a_named_row()
        m.settle_commentator_page_state(rec)
        self.assertNotEqual(rec['commentator_page_state'], 'page_read_no_name')

    def test_a_name_in_a_table_says_table(self):
        rec = a_named_row(commentator_page_layout='table')
        m.settle_commentator_page_state(rec)
        self.assertEqual(rec['commentator_page_state'], 'page_read_name_in_table')

    def test_a_name_in_a_block_says_block(self):
        rec = a_named_row(commentator_page_layout='block')
        m.settle_commentator_page_state(rec)
        self.assertEqual(rec['commentator_page_state'], 'page_read_name_in_block')

    def test_a_row_that_never_said_where_keeps_the_word_it_had(self):
        rec = a_named_row()
        m.settle_commentator_page_state(rec)
        self.assertEqual(rec['commentator_page_state'], 'page_printed_the_name')

    def test_the_layout_can_come_from_the_page_evidence(self):
        rec = a_named_row(commentator_page_evidence={'source_url': YS_SLUG, 'layout': 'table',
                                                     'read_at_utc': '2026-12-14T03:01:10Z'})
        m.settle_commentator_page_state(rec)
        self.assertEqual(rec['commentator_page_state'], 'page_read_name_in_table')

    def test_a_page_that_is_really_another_page_still_says_nobody(self):
        rec = a_named_row(commentator_page_url=OTHER)
        m.settle_commentator_page_state(rec)
        self.assertEqual(rec['commentator_page_state'], 'page_read_no_name')

    def test_the_three_words_are_in_the_closed_set(self):
        for word in ('page_read_no_name', 'page_read_name_in_table', 'page_read_name_in_block'):
            self.assertIn(word, m.COMMENTATOR_PAGE_STATES)


class TheArticleIsNotADifferentMan(unittest.TestCase):
    """One rule decides this now: `person_name.same_name` (2026-12-15, parent: one matcher for a person's name).

    The article is not stripped anywhere - the comparison form keeps the word - so the bar that joins «أحمد الخير»
    and «أحمد خير» is the measured 0.8 similarity, not a leading `ال` coming off the front of a name.
    """

    def test_the_article_is_one_name(self):
        # the comparison form keeps the article (`الخير` stays `الخير`), so it is the bar that joins the two
        # spellings, not a fold that eats the word
        self.assertEqual(person_name.norm('أحمد الخير'), 'احمد الخير')
        self.assertTrue(person_name.same_name('أحمد الخير', 'أحمد خير'))

    def test_two_different_men_are_two_keys(self):
        self.assertFalse(person_name.same_name('أحمد الخير', 'محمد الكواليني'))


if __name__ == '__main__':
    unittest.main()
