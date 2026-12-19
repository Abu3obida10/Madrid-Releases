"""A published file carries Latin digits; the Qur'an is the one named exception.

Owner 2026-12-19 (parent): Arabic-Indic only in Qur'anic content. The counter names every file and excludes the
Qur'an by name, so the exception cannot spread by accident.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'scripts'))
import count_arabic_indic_digits as cad  # noqa: E402


class TheCounterNamesEveryFile(unittest.TestCase):
    def test_a_file_with_arabic_indic_digits_is_counted(self):
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, 'x.json'), 'w', encoding='utf-8') as fh:
                json.dump({'note': 'على ٣٦٥ و٤'}, fh, ensure_ascii=False)
            # ٣٦٥ is three digits and ٤ is one: four characters, not two
            self.assertEqual(cad.report(['x.json'], root=tmp)['x.json'], 4)

    def test_latin_digits_are_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, 'x.json'), 'w', encoding='utf-8') as fh:
                json.dump({'note': 'على 365'}, fh, ensure_ascii=False)
            self.assertEqual(cad.report(['x.json'], root=tmp)['x.json'], 0)

    def test_the_quran_is_named_apart(self):
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, 'quran.json'), 'w', encoding='utf-8') as fh:
                json.dump({'ayah': '١٢٣'}, fh, ensure_ascii=False)
            self.assertEqual(cad.report(['quran.json'], root=tmp)['quran.json'], 'quran_excluded')

    def test_a_file_that_cannot_be_read_is_none_not_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(cad.report(['missing.json'], root=tmp)['missing.json'])


if __name__ == '__main__':
    unittest.main()
