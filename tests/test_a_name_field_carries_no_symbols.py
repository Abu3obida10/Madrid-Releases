"""A name field carries a name: letters and spaces, and the marks a name can need.

Owner 2026-12-18 15:16 Cairo (parent): `🎤 حفيظ دراجي` reached `commentator_ar` on the published centre and the
card drew the microphone beside the slot. Measured the same hour on the served centre: 1 row in 880 carried a
symbol in the name, 0 in match_channels.json, and the ysscores page for the same fixture prints it bare - the
symbol is decoration, not a name. It also broke matching: a decorated name never equals the bare one, so the row
counted as "not the same name" and fell back to the schedule's spelling.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import commentator_lane as L  # noqa: E402


class ANameCarriesNoSymbols(unittest.TestCase):
    def test_a_microphone_in_front_is_taken_out(self):
        self.assertEqual('حفيظ دراجي', L.clean_name('🎤 حفيظ دراجي'))

    def test_a_symbol_in_the_middle_is_taken_out(self):
        self.assertEqual('حفيظ دراجي', L.clean_name('حفيظ 🎤 دراجي'))

    def test_mixed_symbols_and_brackets_are_taken_out(self):
        self.assertEqual('محمد حسين', L.clean_name('★ (محمد) حسين ★'))

    def test_a_clean_name_is_untouched(self):
        for name in ('حفيظ دراجي', 'Abdullah Alghamedi', 'عبد الله المحيسن', "L'Équipe", 'Jean-Pierre'):
            self.assertEqual(name, L.clean_name(name))

    def test_decoration_only_cleans_to_nothing(self):
        self.assertEqual('', L.clean_name('🎤'))
        self.assertEqual('', L.clean_name('★ 🎤 ★'))
        self.assertEqual('', L.clean_name('   '))
        self.assertEqual('', L.clean_name(None))

    def test_a_decorated_value_on_the_row_is_replaced_by_the_clean_one(self):
        obj = {'commentator_ar': '🎤 حفيظ دراجي'}
        moved = L.set_commentator(obj, 'حفيظ دراجي', 'ysscores', field='commentator_ar')
        self.assertTrue(moved)
        self.assertEqual('حفيظ دراجي', obj['commentator_ar'])
        self.assertEqual('🎤 حفيظ دراجي', obj['commentator_previous'])

    def test_a_value_that_is_only_decoration_writes_nothing_and_invents_nothing(self):
        obj = {'commentator_ar': 'حفيظ دراجي'}
        moved = L.set_commentator(obj, '🎤', 'ysscores', field='commentator_ar')
        self.assertFalse(moved)
        self.assertEqual('حفيظ دراجي', obj['commentator_ar'])


if __name__ == '__main__':
    unittest.main()
