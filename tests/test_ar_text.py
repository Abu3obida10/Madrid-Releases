"""One Arabic rule, held against the three rows that were wrong in the served files.

the cases below are not invented. Each one is a row that shipped, named by its match
key, and each one is a comparison the pipeline answered wrongly because the two spellings were compared as bytes:

  * `2026-12-05|15:30|ys:8525|ys:10235` merged `فيلم تيلبورغ II` away against `فيلم تيلبورغ ٢`, and the served
    match_scorers.json now prints the ٢ form only: a search for the Latin form returns nothing;
  * `2026-12-05|19:45|ys:8588|ys:9746` merged `لو هافر` away against `لوهافر`;
  * `2026-12-02|23:00|ys:10077|ys:10089` carries that key and `date = 2026-12-03` in the same object, so a reader
    walking the date and a reader walking the key disagree about the day.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import ar_text as ar  # noqa: E402
import match_identity as M  # noqa: E402


class ANumeralInAClubNameIsTheSameNumber(unittest.TestCase):

    def test_willem_ii_and_willem_two_are_one_club(self):
        latin = 'فيلم تيلبورغ II'
        arabic = 'فيلم تيلبورغ ٢'
        self.assertNotEqual(latin, arabic, 'the two spellings that shipped are different bytes')
        self.assertTrue(ar.same_name(latin, arabic))

    def test_every_digit_system_the_sources_send_reads_the_same(self):
        for spelling in ('فيلم تيلبورغ 2', 'فيلم تيلبورغ ٢', 'فيلم تيلبورغ ۲', 'فيلم تيلبورغ II',
                         'فيلم تيلبورغ Ⅱ'):
            self.assertEqual(ar.name_key(spelling), ar.name_key('فيلم تيلبورغ 2'), spelling)

    def test_the_published_key_form_is_left_alone(self):
        # the 1064 served match keys were built with key(); a fold that moved it would re-key the files
        self.assertEqual(ar.key('فيلم تيلبورغ II'), ar.fold('فيلم تيلبورغ II'))
        self.assertNotEqual(ar.key('فيلم تيلبورغ II'), ar.key('فيلم تيلبورغ 2'))

    def test_the_comparison_form_keeps_the_hamza_carriers_the_published_keys_fold(self):
        # `match_identity.norm_team` folds ئ and ؤ, and it built the 1064 published keys: الطائي/الطايي is one club
        self.assertEqual(ar.name_key('الطائي'), ar.name_key('الطايي'))
        self.assertEqual(ar.name_key('مسؤول'), ar.name_key('مسوول'))

    def test_a_roman_token_inside_a_word_is_not_a_numeral(self):
        self.assertNotEqual(ar.name_key('Ivrea'), ar.name_key('4rea'))


class ASpaceInsideTheNameIsNotADifferentClub(unittest.TestCase):

    def test_le_havre_with_and_without_the_space(self):
        spaced, joined = 'لو هافر', 'لوهافر'
        self.assertNotEqual(spaced, joined)
        self.assertTrue(ar.same_name(spaced, joined))

    def test_the_invisible_characters_a_page_carries_do_not_split_a_name(self):
        for spelling in ('ال\u200fأهلي', 'الأهلي\u200b', '\ufeffالأهلي', 'ال\u00a0أهلي', 'الاهلي\u0640'):
            self.assertTrue(ar.same_name(spelling, 'الأهلي'), repr(spelling))


class TheDateAPrintsIsTheDateInItsKey(unittest.TestCase):

    def test_the_row_that_shipped_two_dates_is_caught(self):
        row = {'match_key': '2026-12-02|23:00|ys:10077|ys:10089', 'date': '2026-12-03'}
        self.assertEqual(M.date_conflict(row), ('2026-12-02', '2026-12-03'))

    def test_the_rule_is_the_utc_date_of_the_kickoff(self):
        self.assertEqual(M.match_date('2026-12-02T23:00:00Z'), '2026-12-02')
        self.assertEqual(M.match_date('2026-12-02T23:00:00+02:00'), '2026-12-02')
        self.assertEqual(M.match_date(None), '')

    def test_the_writer_moves_the_date_and_keeps_what_the_row_printed(self):
        row = {'match_key': '2026-12-02|23:00|ys:10077|ys:10089', 'date': '2026-12-03'}
        self.assertTrue(M.date_from_key(row))
        self.assertEqual(row['date'], '2026-12-02')
        self.assertEqual(row['date_from_source'], '2026-12-03')
        self.assertFalse(M.date_from_key(row), 'a row that already agrees is not moved again')

    def test_a_row_whose_date_agrees_is_silent(self):
        self.assertIsNone(M.date_conflict({'match_key': '2026-12-05|19:45|ys:8588|ys:9746',
                                           'date': '2026-12-05'}))


if __name__ == '__main__':
    unittest.main()
