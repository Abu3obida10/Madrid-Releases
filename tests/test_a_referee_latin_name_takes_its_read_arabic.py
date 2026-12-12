"""A Latin-only referee takes the Arabic spelling read off a live page, and never a guess.

2026-12-12: in a 72-hour window 47 fixtures carried a referee, 36 had both spellings and 11 had the Latin only, so
those 11 printed a Latin name inside an Arabic screen. The map holds 11 entries, each read from a page; nothing in it
is a transliteration.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

import build_match_center as B  # noqa: E402


class TheMapFillsOnlyWhatItKnows(unittest.TestCase):
    def setUp(self):
        self.table = B.load_referee_ar_filled()

    def test_the_map_is_not_empty_so_this_proves_something(self):
        self.assertEqual(11, len(self.table), 'referee_ar_filled.json is missing or empty, so these tests prove nothing')

    def test_a_known_latin_name_takes_its_arabic(self):
        rec = {'referee_latin': 'Miguel Ortiz'}
        self.assertEqual(1, B.apply_referee_ar_lookup(rec, self.table))
        self.assertEqual('ميغيل أنخيل أورتيز', rec['referee_ar'])
        self.assertEqual('referee_ar_filled.json', rec['referee_ar_provenance']['source'])

    def test_an_unknown_latin_name_is_left_alone(self):
        rec = {'referee_latin': 'Nobody In The Map'}
        self.assertEqual(0, B.apply_referee_ar_lookup(rec, self.table))
        self.assertIsNone(rec.get('referee_ar'))
        self.assertNotIn('referee_ar_provenance', rec)

    def test_a_name_that_is_already_arabic_is_never_replaced(self):
        rec = {'referee_ar': 'موجود', 'referee_latin': 'Miguel Ortiz'}
        self.assertEqual(0, B.apply_referee_ar_lookup(rec, self.table))
        self.assertEqual('موجود', rec['referee_ar'])

    def test_the_key_is_the_latin_name_exactly(self):
        rec = {'referee_latin': 'miguel ortiz'}
        self.assertEqual(0, B.apply_referee_ar_lookup(rec, self.table),
                         'the key is the Latin name as the centre carries it, not a folded form')


if __name__ == '__main__':
    unittest.main()
