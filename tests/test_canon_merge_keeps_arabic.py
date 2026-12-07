"""A merge must not leave a club printable only in Latin.

Owner 2026-12-07: ys:1585 (Kalamata) and ys:4493 (Levadiakos) recorded a merge from an Arabic name and carried no
Arabic name at all, so on an Arabic card they could only print in Latin.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import build_canon  # noqa: E402


class RestoreLostArabic(unittest.TestCase):
    def test_the_name_recorded_by_the_merge_comes_back(self):
        rec = {'cid': 'ys:1585', 'names_ar': [], 'names_latin': ['Kalamata'], 'merged_from': ['n:كالاماتا']}
        self.assertTrue(build_canon.restore_lost_arabic(rec))
        self.assertEqual(rec['names_ar'], ['كالاماتا'])
        self.assertIn('merged_from', rec['names_ar_from'])

    def test_a_team_that_has_its_arabic_name_is_left_alone(self):
        rec = {'cid': 'ys:1', 'names_ar': ['الأهلي'], 'names_latin': [], 'merged_from': ['n:الأهلي القاهرة']}
        self.assertFalse(build_canon.restore_lost_arabic(rec))
        self.assertEqual(rec['names_ar'], ['الأهلي'])
        self.assertNotIn('names_ar_from', rec)

    def test_nothing_is_invented_when_the_history_has_no_arabic_name(self):
        rec = {'cid': 'ys:1', 'names_ar': [], 'names_latin': ['Panathinaikos'], 'merged_from': []}
        self.assertFalse(build_canon.restore_lost_arabic(rec))
        self.assertEqual(rec['names_ar'], [])

    def test_the_most_recorded_spelling_wins(self):
        rec = {'cid': 'ys:1', 'names_ar': [], 'merged_from': ['n:ليفادياكوس', 'n:ليفادياكوس', 'n:ليفاديا']}
        build_canon.restore_lost_arabic(rec)
        self.assertEqual(rec['names_ar'], ['ليفادياكوس'])


if __name__ == '__main__':
    unittest.main()
