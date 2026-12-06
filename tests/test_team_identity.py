"""The club-identity rule, with the cases that fooled us.

2026-12-06: "شالكه x دورتموند" was reported as a missing fixture while "شالكه x بوروسيا دورتموند" was in the file
(name equality). The repair that followed ate two real fixtures by matching home and away legs (name containment
with no date rule). And "الأهلي" is four clubs, so a bare name must never bind one to another.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import team_identity as T


class SimilarNameTest(unittest.TestCase):
    def test_qualifier_prefix_is_the_same_club(self):
        self.assertTrue(T.similar_name('دورتموند', 'بوروسيا دورتموند'))

    def test_numeric_suffix_is_the_same_club(self):
        self.assertTrue(T.similar_name('ستاد بريست', 'ستاد بريست 29'))

    def test_different_clubs_do_not_match(self):
        self.assertFalse(T.similar_name('ريال مدريد', 'أتلتيكو مدريد'))

    def test_a_two_letter_fragment_never_matches(self):
        self.assertFalse(T.similar_name('ري', 'ريال مدريد'))

    def test_empty_never_matches(self):
        self.assertFalse(T.similar_name('', 'ريال مدريد'))


class SameTeamTest(unittest.TestCase):
    def test_the_id_decides_when_both_sides_have_one(self):
        self.assertTrue(T.same_team('دورتموند', 9789, 'بوروسيا دورتموند', '9789'))

    def test_two_ids_that_differ_never_match_even_with_the_same_name(self):
        self.assertFalse(T.same_team('الأهلي', 101745, 'الأهلي', 517894))

    def test_a_bare_ambiguous_name_never_binds(self):
        amb = {'الاهلي'}
        self.assertFalse(T.same_team('الأهلي', None, 'الأهلي المصري', None, ambiguous=amb))

    def test_an_unambiguous_contained_name_binds_without_ids(self):
        self.assertTrue(T.same_team('دورتموند', None, 'بوروسيا دورتموند', None, ambiguous=set()))

    def test_one_id_alone_is_not_enough(self):
        # only one side carries an id: fall through to the name rule, do not assume a match
        self.assertFalse(T.same_team('ريال مدريد', 1, 'أتلتيكو مدريد', None))

    def test_ambiguous_names_come_from_the_canon(self):
        teams = [{'cid': 'ys:1', 'name_ar': 'الأهلي'}, {'cid': 'ys:2', 'name_ar': 'الأهلي'},
                 {'cid': 'ys:3', 'name_ar': 'دورتموند'}]
        amb = T.ambiguous_names(teams)
        self.assertIn(T.norm('الأهلي'), amb)
        self.assertNotIn(T.norm('دورتموند'), amb)


if __name__ == '__main__':
    unittest.main()
