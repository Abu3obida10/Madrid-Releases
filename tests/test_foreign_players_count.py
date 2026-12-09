"""squad.foreign_players compares like with like.

Owner 2026-12-09 (parent 12:07): 401 of 405 team blocks printed every squad member as foreign because the team's
country is a code and the member's is a name.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_match_details as B  # noqa: E402


class CountForeign(unittest.TestCase):
    def test_a_code_home_and_name_members_pair_through_the_page(self):
        countries = ['Spain', 'Spain', 'Poland', 'France']
        self.assertEqual(B.count_foreign(countries, 'ESP', {'esp': 'spain', 'pol': 'poland'}), 2)

    def test_the_old_answer_was_everybody(self):
        countries = ['Spain'] * 24 + ['Poland', 'France']
        self.assertNotEqual(B.count_foreign(countries, 'ESP', {'esp': 'spain'}), len(countries))
        self.assertEqual(B.count_foreign(countries, 'ESP', {'esp': 'spain'}), 2)

    def test_a_home_the_page_never_pairs_is_none_not_a_count_of_everybody(self):
        self.assertIsNone(B.count_foreign(['Spain', 'Poland'], 'ESP', {}))

    def test_a_home_that_already_matches_by_name(self):
        self.assertEqual(B.count_foreign(['United States', 'Mexico'], 'United States', {}), 1)

    def test_a_national_team_has_no_foreign_players(self):
        # Owner 2026-12-09 (parent 12:26): INT is a national team, and its squad is all of one country by definition.
        self.assertEqual(B.count_foreign(['Senegal'] * 18, 'INT', {}), 0)
        self.assertEqual(B.count_foreign([], 'INT', {}), 0)
        self.assertEqual(B.count_foreign(['Spain', 'France'], ' int ', {}), 0)

    def test_a_club_whose_code_the_page_never_pairs_stays_none(self):
        self.assertIsNone(B.count_foreign(['Wales', 'Scotland'], 'ENG', {}))

    def test_no_countries_is_none(self):
        self.assertIsNone(B.count_foreign([], 'ESP', {'esp': 'spain'}))
        self.assertIsNone(B.count_foreign(['Spain'], None, {}))

    def test_case_and_spaces_do_not_matter(self):
        self.assertEqual(B.count_foreign([' spain ', 'POLAND'], 'esp', {'esp': 'Spain'}), 1)


if __name__ == '__main__':
    unittest.main()
