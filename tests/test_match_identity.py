"""One fixture identity, so two lanes cannot disagree about whether they are looking at the same match.

Owner 2026-12-07. The centre, its projection and the guard each carried their own copy of the same normalisation,
and match_stats carried none. These are the cases that made the copies matter.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import match_identity as M  # noqa: E402


class NormTeam(unittest.TestCase):
    def test_harakat_and_tatweel_are_not_a_different_club(self):
        self.assertEqual(M.norm_team('الأهـــلي'), M.norm_team('الاهلي'))

    def test_alef_and_ya_and_ta_forms_fold(self):
        self.assertEqual(M.norm_team('إسماعيلى'), M.norm_team('اسماعيلي'))

    def test_spacing_and_case_do_not_matter(self):
        self.assertEqual(M.norm_team('Real  Madrid'), M.norm_team('real madrid'))

    def test_two_clubs_stay_two(self):
        self.assertNotEqual(M.norm_team('الأهلي'), M.norm_team('الأهلي طرابلس'))


class FixtureKey(unittest.TestCase):
    def test_a_row_without_a_date_has_no_identity(self):
        self.assertIsNone(M.fixture_key(None, 'فينيسيا', 'ساسولو'))

    def test_a_row_without_a_side_has_no_identity(self):
        self.assertIsNone(M.fixture_key('2026-12-07', '', 'ساسولو'))

    def test_the_same_fixture_written_two_ways_is_one_key(self):
        a = M.fixture_key('2026-12-07', 'فينيسيا', 'ساسولو')
        b = M.fixture_key('2026-12-07T17:30:00Z', 'فينيسيـا', 'ساسولو')
        self.assertEqual(a, b)

    def test_a_row_whose_fields_are_named_differently_still_keys(self):
        row = {'kickoff_utc': '2026-12-07T17:30:00Z', 'home_name_ar': 'فينيسيا', 'away_name_ar': 'ساسولو'}
        self.assertEqual(M.fixture_key_of(row), ('2026-12-07', M.norm_team('فينيسيا'), M.norm_team('ساسولو')))

    def test_the_home_and_away_sides_are_not_interchangeable(self):
        self.assertNotEqual(M.fixture_key('2026-12-07', 'فينيسيا', 'ساسولو'),
                            M.fixture_key('2026-12-07', 'ساسولو', 'فينيسيا'))


if __name__ == '__main__':
    unittest.main()
