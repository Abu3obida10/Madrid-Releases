#!/usr/bin/env python3
"""Two letters that only differ by keyboard are normalised; the two that differ by name are not.

2026-12-11 (parent): five Arabic letters in the published names are not in the app's font, so Android falls back to
the system face for the one glyph and it prints at a different weight inside the name. ک (U+06A9) is ك and ی (U+06CC)
is ي written on a Persian keyboard - the same letter, so normalising them changes no word. گ (U+06AF) and چ (U+0686)
are different letters from غ and تش, and turning one into the other is a decision about a name: those live in the name
tables with evidence, not in this pass.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, 'scripts'))

import arabic_fields as A  # noqa: E402


class Normalising(unittest.TestCase):
    def test_the_two_keyboard_letters_are_rewritten_and_the_word_is_unchanged(self):
        doc = {'name_ar': 'سعید کریم آذر'}
        got = A.normalise_arabic_letters(doc)
        self.assertEqual(doc['name_ar'], 'سعيد كريم آذر')
        self.assertEqual(got['changed_strings'], 1)
        self.assertEqual(got['before'].get('ی'), 2)
        self.assertNotIn('ی', got['after'])

    def test_gaf_and_tcheh_are_left_alone(self):
        doc = {'name_ar': 'گل گهر سيرجان', 'venue': {'name_ar': 'أورّيچي'}}
        before = A.arabic_chars_without_glyph(doc)
        A.normalise_arabic_letters(doc)
        self.assertEqual(doc['name_ar'], 'گل گهر سيرجان')
        self.assertEqual(doc['venue']['name_ar'], 'أورّيچي')
        self.assertEqual(A.arabic_chars_without_glyph(doc), before)

    def test_a_count_is_reported_before_and_after(self):
        # the last letter is U+06CC (Farsi yeh), not U+064A - that is the whole point of the test
        doc = {'home_ar': '\u062a\u0631\u0627\u06a9\u062a\u0648\u0631\u0633\u0627\u0632\u06cc'}
        got = A.normalise_arabic_letters(doc)
        self.assertEqual(got['before'], {'ک': 1, 'ی': 1})
        self.assertEqual(got['after'], {})

    def test_bookkeeping_subtrees_are_not_rewritten(self):
        doc = {'name_ar': 'عادي', 'note': {'said_ar': 'سعید'}}
        A.normalise_arabic_letters(doc)
        self.assertEqual(doc['note']['said_ar'], 'سعید', 'a record of what a source said is not a name to rewrite')


if __name__ == '__main__':
    unittest.main()
