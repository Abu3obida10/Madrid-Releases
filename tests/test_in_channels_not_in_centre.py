#!/usr/bin/env python3
"""A fixture in one published file and not in the other is a gap nobody can see.

Owner 2026-12-17 (parent 16:56 Cairo): eight fixtures were in match_channels.json with their names and their
competition - three Egyptian second-division matches that had finished, two the channels layer marks delayed, and
three more - and no centre row existed for any of them. Finding them meant opening two files and comparing them by
hand, and the three that had been sitting for hours were found only because someone happened to look.

The counter names them and says why each one is missing. Two of the reasons are decisions and two are defects, and
the difference is the whole point: `out_of_scope_34` is the owner's own fence, `not_built` is this builder failing
to do its job. A single number would let the second hide inside the first.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import build_match_center as B


def ch(key, comp, home='كفر الزيات', away='الإنتاج الحربي', ko='2026-12-17T12:30:00Z'):
    return {'match_key': key, 'competition_ar': comp, 'home_name_ar': home, 'away_name_ar': away,
            'kickoff_utc': ko, 'match_state': None}


def ct(key, comp='الدوري الإسباني'):
    return {'match_key': key, 'competition_ar': comp, 'home_ar': 'ريال مدريد', 'away_ar': 'برشلونة'}


class TheGapIsNamedWithItsReason(unittest.TestCase):
    def test_a_hidden_competition_is_his_decision_not_a_defect(self):
        rows = B.channels_rows_not_in_the_centre(
            [ch('2026-12-17|12:30|ys:1|ys:2', 'دوري الدرجة الثانية المصري')], [ct('k-elsewhere')],
            hidden={'دوري الدرجة الثانية المصري'}, in_scope={'الدوري الإسباني'})
        self.assertEqual([r['why'] for r in rows], ['out_of_scope_34'])
        self.assertEqual(rows[0]['home_ar'], 'كفر الزيات')
        self.assertEqual(rows[0]['away_ar'], 'الإنتاج الحربي')

    def test_his_own_competition_with_no_row_is_a_defect_in_this_builder(self):
        rows = B.channels_rows_not_in_the_centre(
            [ch('2026-12-17|12:30|ys:1|ys:2', 'الدوري المصري')], [], hidden=set(), in_scope={'الدوري المصري'})
        self.assertEqual([r['why'] for r in rows], ['not_built'])

    def test_a_string_the_table_never_classified_is_its_own_reason(self):
        rows = B.channels_rows_not_in_the_centre(
            [ch('2026-12-17|12:30|ys:1|ys:2', 'بطولة لم يصنفها الجدول')], [], hidden=set(),
            in_scope={'الدوري الإسباني'})
        self.assertEqual([r['why'] for r in rows], ['not_in_the_table'])

    def test_a_fixture_the_centre_carries_is_not_a_gap(self):
        key = '2026-12-17|12:30|ys:1|ys:2'
        rows = B.channels_rows_not_in_the_centre([ch(key, 'الدوري المصري')], [ct(key, 'الدوري المصري')],
                                                 hidden=set(), in_scope={'الدوري المصري'})
        self.assertEqual(rows, [])

    def test_a_re_keyed_centre_row_still_answers_for_its_old_key(self):
        old = '2026-12-17|12:30|ys:1|ys:2'
        row = dict(ct('2026-12-17|NA|ys:1|ys:2', 'الدوري المصري'), legacy_keys=[old])
        rows = B.channels_rows_not_in_the_centre([ch(old, 'الدوري المصري')], [row], hidden=set(),
                                                 in_scope={'الدوري المصري'})
        self.assertEqual(rows, [])

    def test_a_channels_row_with_no_time_is_the_fixture_the_centre_published_with_one(self):
        """The 23 false gaps: a `date|NA|` channels key against the centre's `date|14:30|` row for the same fixture."""
        rows = B.channels_rows_not_in_the_centre(
            [ch('2026-12-16|NA|ys:582816|ys:272869', 'دوري الدرجة الأولى السعودي', ko=None)],
            [ct('2026-12-16|14:30|ys:582816|ys:272869', 'دوري الدرجة الأولى السعودي')],
            hidden=set(), in_scope={'دوري الدرجة الأولى السعودي'})
        self.assertEqual(rows, [])

    def test_the_same_ids_on_another_date_are_not_the_same_fixture(self):
        rows = B.channels_rows_not_in_the_centre(
            [ch('2026-12-16|14:30|ys:582816|ys:272869', 'دوري الدرجة الأولى السعودي')],
            [ct('2026-12-17|14:30|ys:582816|ys:272869', 'دوري الدرجة الأولى السعودي')],
            hidden=set(), in_scope={'دوري الدرجة الأولى السعودي'})
        self.assertEqual([r['why'] for r in rows], ['not_built'])

    def test_a_channels_row_with_no_time_at_all_says_so_rather_than_calling_this_builder_wrong(self):
        rows = B.channels_rows_not_in_the_centre(
            [ch('2027-01-10|NA|ys:8633|ys:8581', 'الدوري الإسباني', ko=None)], [], hidden=set(),
            in_scope={'الدوري الإسباني'})
        self.assertEqual([r['why'] for r in rows], ['no_kickoff'])

    def test_the_rows_are_ordered_by_kickoff(self):
        rows = B.channels_rows_not_in_the_centre(
            [ch('b', 'دوري الدرجة الثانية المصري', ko='2026-12-17T15:00:00Z'),
             ch('a', 'دوري الدرجة الثانية المصري', ko='2026-12-17T12:30:00Z')],
            [], hidden={'دوري الدرجة الثانية المصري'}, in_scope=set())
        self.assertEqual([r['match_key'] for r in rows], ['a', 'b'])


class TheGapIsNotOneNumber(unittest.TestCase):
    """2026-12-17 (parent 17:07 Cairo): one number for the gap made 405 rows of his own fence read as a shortfall.
    `in_scope_gap` is the defect and must be 0; `out_of_scope` is the decision working."""

    def _split(self, rows):
        in_scope = [r for r in rows if r['why'] in ('not_built', 'not_in_the_table')]
        return len(in_scope), len([r for r in rows if r['why'] == 'out_of_scope_34']), \
            len([r for r in rows if r['why'] == 'no_kickoff'])

    def test_a_hidden_competition_is_out_of_scope_and_never_a_defect(self):
        rows = B.channels_rows_not_in_the_centre(
            [ch('a', 'دوري الدرجة الثانية المصري'), ch('b', 'الدوري الليبي')], [],
            hidden={'دوري الدرجة الثانية المصري', 'الدوري الليبي'}, in_scope={'الدوري الإسباني'})
        self.assertEqual(self._split(rows), (0, 2, 0))

    def test_a_fixture_of_his_with_no_row_is_the_defect(self):
        rows = B.channels_rows_not_in_the_centre(
            [ch('a', 'الدوري الإسباني')], [], hidden=set(), in_scope={'الدوري الإسباني'})
        self.assertEqual(self._split(rows), (1, 0, 0))

    def test_a_matchday_with_no_time_is_the_channels_files_state(self):
        rows = B.channels_rows_not_in_the_centre(
            [ch('a', 'دوري الدرجة الثانية المصري', ko=None)], [],
            hidden={'دوري الدرجة الثانية المصري'}, in_scope=set())
        self.assertEqual(self._split(rows), (0, 0, 1))


if __name__ == '__main__':
    unittest.main()
