"""The club id a lineup side publishes, and the check that a lineup belongs to its fixture.

Owner 2026-12-08 (parent): `team_id` in a lineup file was the reading source's own id under a name that means
the centre's club id everywhere else, 48 of 56 sides on 2026-12-07 did not match the centre, and one source id
was attached to two different clubs. These tests pin the three things that fix must not get wrong: the id that
is written is the centre's, a shared source id is withheld rather than guessed, and a document whose teams are
not the fixture's teams is refused instead of published.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import lineup_team_ids as L  # noqa: E402


def centre_row(key, home_ar, away_ar, home_id, away_id):
    return {'match_key': key, 'home_ar': home_ar, 'away_ar': away_ar,
            'home_team_id': home_id, 'away_team_id': away_id}


def doc(key, home, away, source='365scores'):
    return {'match_key': key, 'lineup_source': source, 'home': home, 'away': away}


def side(name_ar, source_team_id, starters=11):
    return {'team_name_ar': name_ar, 'team_id': source_team_id,
            'starters': [{'player_id': 'p%d' % i} for i in range(starters)]}


class TeamIdTest(unittest.TestCase):
    def setUp(self):
        self.centre = L.centre_by_key([
            centre_row('k1', 'الزلفي', 'ضمك', 1699506, 582823),
            centre_row('k2', 'القادسية', 'الشمال', 101919, 101904),
            centre_row('k3', 'السد', 'القوة الجوية', 101895, 101656),
        ])

    def test_the_written_id_is_the_centres_id_not_the_sources(self):
        d = doc('k1', side('الزلفي', 19111), side('ضمك', 24241))
        index, changed = L.apply_all([d], self.centre)
        self.assertEqual(['k1'], changed)
        self.assertEqual(1699506, d['home']['team_id'])
        self.assertEqual(582823, d['away']['team_id'])
        self.assertEqual(19111, d['home']['source_team_id'])
        self.assertEqual(24241, d['away']['source_team_id'])
        self.assertNotIn('team_id_absent_reason', d['home'])

    def test_a_source_id_two_clubs_share_is_withheld_and_the_row_stays(self):
        # 9988 is Royal Antwerp's FotMob id on a page that was filed under two different Qatari fixtures
        a = doc('k2', side('القادسية', 9988), side('الشمال', 7081), source='FotMob')
        b = doc('k3', side('السد', 9988), side('القوة الجوية', 8203), source='FotMob')
        index, _ = L.apply_all([a, b], self.centre)
        self.assertEqual(2, len(index[('FotMob', '9988')]))
        for d in (a, b):
            self.assertIsNone(d['home']['team_id'])
            self.assertEqual(L.AMBIGUOUS, d['home']['team_id_absent_reason'])
            self.assertEqual(9988, d['home']['source_team_id'])
        # the row keeps its name and its eleven: only the id is withheld
        self.assertEqual('القادسية', a['home']['team_name_ar'])
        self.assertEqual(11, len(a['home']['starters']))
        # a unique id in the same document still resolves
        self.assertEqual(101656, b['away']['team_id'])
        self.assertNotIn('team_id_absent_reason', b['away'])
        self.assertEqual(101904, a['away']['team_id'])

    def test_a_fixture_the_centre_does_not_carry_is_left_untouched(self):
        d = doc('k9', side('الزلفي', 19111), side('ضمك', 24241))
        _, changed = L.apply_all([d], self.centre)
        self.assertEqual([], changed)
        self.assertEqual(19111, d['home']['team_id'])
        self.assertNotIn('source_team_id', d['home'])

    def test_running_twice_changes_nothing_the_second_time(self):
        d = doc('k1', side('الزلفي', 19111), side('ضمك', 24241))
        L.apply_all([d], self.centre)
        _, changed = L.apply_all([d], self.centre)
        self.assertEqual([], changed)


class FixtureGuardTest(unittest.TestCase):
    def setUp(self):
        self.centre = L.centre_by_key([centre_row('k2', 'القادسية', 'الشمال', 101919, 101904)])

    def test_a_document_for_another_match_is_refused(self):
        # the file published under القادسية x الشمال carried Sporting Charleroi x Royal Antwerp
        d = {'match_key': 'k2', 'lineup_source': 'FotMob',
             'home': {'team_name_latin': 'Sporting Charleroi', 'team_id': 9986},
             'away': {'team_name_latin': 'Royal Antwerp', 'team_id': 9988}}
        ok, why = L.document_matches_centre(d, self.centre)
        self.assertFalse(ok)
        self.assertEqual(L.WRONG_FIXTURE, why)

    def test_the_right_teams_pass_in_arabic(self):
        d = doc('k2', side('القادسية', 8947), side('الشمال', 7081))
        self.assertEqual((True, None), L.document_matches_centre(d, self.centre))

    def test_a_document_with_nothing_to_compare_is_refused(self):
        # no names in either script and no binding: nothing ties this document to the fixture
        d = {'match_key': 'k2', 'home': {'team_id': 8947}, 'away': {'team_id': 7081}}
        ok, why = L.document_matches_centre(d, self.centre)
        self.assertFalse(ok)
        self.assertEqual(L.WRONG_FIXTURE, why)

    def test_one_side_that_verifies_is_enough_to_publish(self):
        # the other side carries no name at all; refusing on that alone would drop a correct sheet
        d = {'match_key': 'k2', 'home': {'team_id': 8947}, 'away': {'team_name_ar': 'الشمال'}}
        self.assertEqual((True, None), L.document_matches_centre(d, self.centre))

    def test_a_longer_arabic_name_still_meets_the_centre(self):
        # بوروسيا دورتموند / دورتموند is the case team_identity exists for; the guard uses the same rule
        centre = L.centre_by_key([centre_row('k4', 'بوروسيا دورتموند', 'شالكه', 11, 12)])
        d = doc('k4', side('دورتموند', 1), side('شالكه', 2))
        self.assertEqual((True, None), L.document_matches_centre(d, centre))

    def test_a_spelling_variant_is_not_a_different_club(self):
        # the feed writes فينيسيا and the sheet writes فينيزيا; refusing this would drop a correct XI
        centre = L.centre_by_key([centre_row('k5', 'فينيسيا', 'ساسولو', 7881, 7943)])
        d = doc('k5', side('فينيزيا', 308), side('ساسولو', 266))
        self.assertEqual((True, None), L.document_matches_centre(d, centre))

    def test_an_id_binding_that_contradicts_the_document_refuses_it(self):
        # القادسية's 365 id is 8947; a sheet carrying 9986 under that key is a different club, whatever it says
        d = doc('k2', {'team_name_ar': 'القادسية', 'team_id': 9986},
                {'team_name_ar': 'الشمال', 'team_id': 7081})
        ok, why = L.document_matches_centre(d, self.centre, {'365scores': {'101919': '8947', '101904': '7081'}})
        self.assertFalse(ok)
        self.assertEqual(L.WRONG_FIXTURE, why)


if __name__ == '__main__':
    unittest.main()
