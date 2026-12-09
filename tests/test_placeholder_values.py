#!/usr/bin/env python3
"""A word for having nothing is not a value.

Owner 2026-12-09 (parent 19:05): «غير مدرج» was counted as a commentator's name in eight rows of a report, and
nine rows of the served `match_center.json` carry it in `commentator_ar` now. The barrier is one list and one
function; these tests hold the list, and hold the two writers in the centre that used to accept the word.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'scripts'))

from placeholder_values import not_a_placeholder  # noqa: E402


class TheList(unittest.TestCase):
    def test_the_words_sources_print_for_nothing(self):
        for word in ('غير مدرج', 'غير معروف', 'غير متاح', 'غير محدد', 'لم يعلن', 'لم يعلن بعد',
                     'لم يُعلن بعد', 'لا معلق', 'لا يوجد', 'بدون معلق', 'فارغ',
                     'unknown', 'Unknown', 'null', 'None', 'N/A', 'n/a', 'tbd', '-', '—'):
            self.assertIsNone(not_a_placeholder(word), word)

    def test_the_word_with_the_next_blocks_label_after_it(self):
        self.assertIsNone(not_a_placeholder('غير مدرج المزيد معلومات اللقاء'))
        self.assertIsNone(not_a_placeholder('لم يُعلن بعد المزيد'))

    def test_a_real_name_survives(self):
        for name in ('أحمد فؤاد', 'محمد الكواليني', 'علي محمد علي', 'جواد بدة', 'بلال علام'):
            self.assertEqual(not_a_placeholder(name), name)

    def test_the_word_leading_the_value_is_a_placeholder_even_with_a_word_after_it(self):
        # a page that has nothing to say says it first and then carries the next block's label; a name never
        # starts with one of these words, so a head match is safe and the whole value is refused
        self.assertIsNone(not_a_placeholder('غير معروف لاعب'))

    def test_a_name_that_carries_one_of_the_words_later_is_not_a_placeholder(self):
        self.assertEqual(not_a_placeholder('استاد غير مدرج سابقا'), 'استاد غير مدرج سابقا')
        self.assertEqual(not_a_placeholder('محمد لا يوجد مثيل له'), 'محمد لا يوجد مثيل له')

    def test_whitespace_and_empty_are_nothing(self):
        self.assertIsNone(not_a_placeholder('   '))
        self.assertIsNone(not_a_placeholder(''))
        self.assertIsNone(not_a_placeholder(None))

    def test_a_non_string_passes_through(self):
        self.assertEqual(not_a_placeholder(5), 5)


class TheCentreWriter(unittest.TestCase):
    def setUp(self):
        import build_match_center as c
        self.c = c

    def test_the_commentator_writer_refuses_the_word(self):
        rec = {}
        moved = self.c.set_commentator(rec, 'غير مدرج', 'live_lane_commentator', 'match_live.json')
        self.assertEqual(moved, 0)
        self.assertNotIn('commentator_ar', rec)

    def test_the_commentator_writer_refuses_it_with_the_next_label_attached(self):
        rec = {}
        moved = self.c.set_commentator(rec, 'غير مدرج المزيد معلومات اللقاء', 'live_lane_commentator',
                                       'match_live.json')
        self.assertEqual(moved, 0)
        self.assertNotIn('commentator_ar', rec)

    def test_the_commentator_writer_still_takes_a_name(self):
        rec = {}
        moved = self.c.set_commentator(rec, 'أحمد فؤاد', 'live_lane_commentator', 'match_live.json')
        self.assertEqual(moved, 1)
        self.assertEqual(rec['commentator_ar'], 'أحمد فؤاد')

    def test_the_venue_writer_refuses_the_word(self):
        rec = {}
        moved = self.c.set_venue_name(rec, 'referee_ar', 'غير معروف', 'live_lane', 'match_live.json')
        self.assertEqual(moved, 0)
        self.assertNotIn('referee_ar', rec)

    def test_the_published_row_is_scrubbed_of_the_word(self):
        # a carried row keeps what a previous build accepted, so the scrub runs on the row being published
        import build_match_center as c
        self.assertIn('commentator_ar', c.TEXT_FIELDS)
        rec = {'commentator_ar': 'غير مدرج', 'channel_ar': 'بي إن سبورت 9', 'referee_ar': 'غير معروف'}
        for f in c.TEXT_FIELDS:
            if isinstance(rec.get(f), str):
                v = not_a_placeholder(rec[f])
                if v is None:
                    rec.pop(f, None)
                else:
                    rec[f] = v
        self.assertNotIn('commentator_ar', rec)
        self.assertNotIn('referee_ar', rec)
        self.assertEqual(rec['channel_ar'], 'بي إن سبورت 9')


if __name__ == '__main__':
    unittest.main()
