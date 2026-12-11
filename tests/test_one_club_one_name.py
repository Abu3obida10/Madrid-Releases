"""One club, one name: a spelling variant takes the centre's spelling; a word difference is a different team.

Owner 2026-12-11 (parent). Measured across five published files keyed by team id: 818 teams, 108 written more than one
way. The card, the channels screen and the match document already agree (0 of 806 rows); the variants live in
match_live.json and match_satellite_verified.json, which are read on the same screens.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import team_name_unify as U  # noqa: E402


class ASpellingIsNotAClub(unittest.TestCase):
    def test_a_name_written_two_ways_is_the_same_name(self):
        for a, b in (('فرايبورج', 'فرايبورغ'), ('رايو فاليكانو', 'رايو فاييكانو'), ('سيلتيك', 'سيلتك')):
            self.assertTrue(U.spelling_variant(a, b), a)

    def test_a_name_with_an_extra_word_is_a_different_team(self):
        for a, b in (('الأهلي', 'الأهلي المصري'), ('مالي', 'مالي تحت 17'), ('الهلال', 'الهلال السعودي')):
            self.assertFalse(U.spelling_variant(a, b), a)

    def test_an_abbreviation_is_left_alone_rather_than_guessed(self):
        self.assertFalse(U.spelling_variant('مان سيتي', 'مانشستر سيتي'))
        self.assertFalse(U.spelling_variant('إبسويتش تاون', 'إيبسويتش'))

    def test_the_row_takes_the_centres_spelling_and_records_what_it_had(self):
        row = {'match_key': 'k', 'home_ar': 'فرايبورج', 'away_ar': 'كولن'}
        centre = {'match_key': 'k', 'home_ar': 'فرايبورغ', 'away_ar': 'كولن'}
        moved = U.unify_row(row, centre)
        self.assertEqual(row['home_ar'], 'فرايبورغ')
        self.assertEqual(row['away_ar'], 'كولن')
        self.assertEqual(moved[0]['was'], 'فرايبورج')

    def test_a_qualifier_is_never_merged_and_is_reported(self):
        row = {'match_key': 'k', 'home_ar': 'مالي', 'away_ar': 'x'}
        centre = {'match_key': 'k', 'home_ar': 'مالي تحت 17', 'away_ar': 'x'}
        n, moved, left = U.unify_rows([row], {'k': centre})
        self.assertEqual(n, 0)
        self.assertEqual(row['home_ar'], 'مالي')          # the row keeps its own words
        self.assertEqual(len(left), 1)
        self.assertEqual(left[0]['centre'], 'مالي تحت 17')

    def test_a_row_with_no_centre_row_is_untouched(self):
        row = {'match_key': 'k', 'home_ar': 'فرايبورج'}
        n, moved, left = U.unify_rows([row], {})
        self.assertEqual((n, moved, left), (0, [], []))


if __name__ == '__main__':
    unittest.main()
