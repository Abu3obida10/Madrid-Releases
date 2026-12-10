"""The barrier that turns a word for absence into `None`, and the record it no longer keeps.

2026-12-10: `health/placeholder_refusals.json` had no reader - the writer and the reader were
the same module, no guard and no screen opened it, and the signal it carried was already on the centre row as its
own state. The decision was to remove the record and keep the barrier, because the barrier is what stops the word
reaching the card. These tests hold both halves: the word still becomes `None`, and nothing writes a record again.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'scripts'))

import placeholder_values as pv

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TheBarrier(unittest.TestCase):
    def test_a_word_for_absence_is_not_a_value(self):
        for word in ('غير مدرج', 'غير معروف', 'لم يُعلن بعد', 'لا معلق', 'N/A', 'n/a', '-', '', '   ', None):
            self.assertIsNone(pv.not_a_placeholder(word), word)

    def test_a_name_is_a_name(self):
        for name in ('سعد يحيى', 'منتصر الأزهري', 'حفيظ دراجي'):
            self.assertEqual(pv.not_a_placeholder(name), name)

    def test_a_value_that_is_not_text_is_left_alone(self):
        self.assertEqual(pv.not_a_placeholder(7), 7)

    def test_the_page_word_is_matched_as_the_head_of_a_longer_string(self):
        self.assertIsNone(pv.not_a_placeholder('غير مدرج المزيد معلومات اللقاء'))


class TheRecordIsGone(unittest.TestCase):
    def test_the_module_keeps_no_writer(self):
        for gone in ('REFUSAL_FILE', 'RefusalLog', 'write_refusals', 'read_refusals', 'refusals', 'counts_of'):
            self.assertFalse(hasattr(pv, gone), '%s came back: a record nobody reads is not a record' % gone)

    def test_the_file_is_not_in_the_tree(self):
        self.assertFalse(os.path.exists(os.path.join(ROOT, 'health', 'placeholder_refusals.json')),
                         'the refusal file was removed on 2026-12-10 because nothing read it')

    def test_the_barrier_takes_no_arguments_it_ignores(self):
        with self.assertRaises(TypeError):
            pv.not_a_placeholder('غير مدرج', field='commentator_ar')


class TheTimeCheckStays(unittest.TestCase):
    def test_a_moment_is_a_time_and_a_sentence_is_not(self):
        self.assertTrue(pv.is_a_time('2026-12-10T10:50:27Z'))
        self.assertTrue(pv.is_a_time('2026-12-07T03:05:00+0200'))
        self.assertFalse(pv.is_a_time('منصتان على نفس الماتش بنفس المعلق؛ لا قناة أرضية معلنة'))
        self.assertFalse(pv.is_a_time(''))


if __name__ == '__main__':
    unittest.main()
