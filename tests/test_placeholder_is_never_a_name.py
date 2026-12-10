#!/usr/bin/env python3
"""A word for having nothing is never a name.

03:40 Cairo (parent): p5 stopped the centre serving `commentator_state: announced` beside an
empty name, and the parent called the remaining hole by its root - «غير مدرج» was still being written into the
`commentators` list as if it were a person, so the next build could rebuild the same lie from the same source. 12
of 699 rows on the served centre carried it inside `commentators`. These tests pin both ends: the reader that takes
the page's cells, and the writer that serves the list.
"""
import importlib.util
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

_spec = importlib.util.spec_from_file_location('build_match_center', os.path.join(ROOT, 'scripts',
                                                                                 'build_match_center.py'))
bmc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bmc)

import commentator_job as cj  # noqa: E402


def sub_row(channel, commentator, channel_id='349'):
    """One row of the two-channel markup: the channel link, then the commentator cell."""
    return ('<div class="match-info-item sub"><div class="title">'
            '<a href="/ar/channel/%s" channel_id="%s">%s</a></div>'
            '<div class="content">%s</div></div>' % (channel_id, channel_id, channel, commentator))


class ThePageReaderKeepsTheChannelAndDropsTheWord(unittest.TestCase):
    def test_a_cell_that_says_not_listed_keeps_the_channel_and_no_name(self):
        rows = cj.parse_channels(sub_row('beIN Xtra 5', 'غير مدرج'))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['channel_ar'], 'beIN Xtra 5', 'the channel the page printed is a value')
        self.assertIsNone(rows[0]['commentator_ar'], '«غير مدرج» was passed on as a commentator')

    def test_a_cell_that_names_a_person_keeps_the_name(self):
        rows = cj.parse_channels(sub_row('beIN Xtra 5', 'فارس عوض'))
        self.assertEqual(rows[0]['commentator_ar'], 'فارس عوض')

    def test_the_single_channel_shape_drops_the_word_too(self):
        page = ('<div class="title">القناة</div><div class="content">أون سبورت</div>'
                '<div class="title">المعلق</div><div class="content">لم يعلن بعد</div>')
        rows = cj.parse_channels(page)
        self.assertEqual(rows[0]['channel_ar'], 'أون سبورت')
        self.assertIsNone(rows[0]['commentator_ar'], 'a word for "not announced yet" became a name')


class TheCentreServesNoPlaceholderName(unittest.TestCase):
    def test_a_placeholder_inside_the_list_becomes_none_and_the_channel_stays(self):
        rec = {'match_key': 'k', 'commentator_ar': None, 'commentator_state': 'announced',
               'commentators': [{'channel_ar': 'beIN Xtra 5', 'commentator_ar': 'غير مدرج'}]}
        bmc.apply_channels(rec, {'pairs': [{'channel': 'beIN Xtra 5', 'commentator': None}]})
        self.assertEqual(rec['commentators'], [{'channel_ar': 'beIN Xtra 5', 'commentator_ar': None}],
                         'the word survived in the served list')
        self.assertEqual(rec['commentator_state'], 'not_listed',
                         'the row still claims a commentator it does not have')

    def test_a_real_name_in_the_list_is_untouched(self):
        rec = {'match_key': 'k', 'commentator_ar': 'فارس عوض', 'commentator_state': None,
               'commentators': [{'channel_ar': 'beIN Xtra 5', 'commentator_ar': 'فارس عوض'}]}
        bmc.apply_channels(rec, {'pairs': [{'channel': 'beIN Xtra 5', 'commentator': 'فارس عوض'}]})
        self.assertEqual(rec['commentators'][0]['commentator_ar'], 'فارس عوض')


if __name__ == '__main__':
    unittest.main()
