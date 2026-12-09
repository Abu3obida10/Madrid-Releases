"""The club map: every id has a witness, and a disagreement is a conflict, never a pick."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import resolve_fotmob_team_ids as r  # noqa: E402


class TheBinding(unittest.TestCase):
    def test_the_first_witness_binds_the_club(self):
        seen = {}
        c = r.bind(seen, '101649', '12345', {'method': 'fixture_page_home',
                                             'source_url': 'https://www.fotmob.com/match/1',
                                             'read_at_utc': '2026-12-09T00:00:00Z'})
        self.assertIsNone(c)
        self.assertEqual(seen['101649']['fotmob_team_id'], '12345')
        self.assertEqual(seen['101649']['status'], 'bound')
        self.assertEqual(seen['101649']['source_url'], 'https://www.fotmob.com/match/1')

    def test_a_second_page_naming_the_same_id_is_a_witness_not_a_new_row(self):
        seen = {}
        r.bind(seen, '101649', '12345', {'method': 'fixture_page_home', 'source_url': 'u1',
                                         'read_at_utc': 't'})
        r.bind(seen, '101649', '12345', {'method': 'fixture_page_away', 'source_url': 'u2',
                                         'read_at_utc': 't'})
        self.assertEqual(seen['101649']['witnesses'], 2)

    def test_a_disagreement_is_a_conflict_and_the_first_id_stands(self):
        seen = {}
        r.bind(seen, '101649', '12345', {'method': 'fixture_page_home', 'source_url': 'u1',
                                         'read_at_utc': 't'})
        c = r.bind(seen, '101649', '99999', {'method': 'fixture_page_home', 'source_url': 'u2',
                                             'read_at_utc': 't'})
        self.assertIsNotNone(c)
        self.assertEqual(c['kept'], '12345')
        self.assertEqual(c['rejected'], '99999')
        self.assertEqual(seen['101649']['fotmob_team_id'], '12345')

    def test_nothing_that_is_not_an_id_is_bound(self):
        seen = {}
        self.assertIsNone(r.bind(seen, '', '12345', {'method': 'x'}))
        self.assertIsNone(r.bind(seen, '101649', None, {'method': 'x'}))
        self.assertEqual(seen, {})


class TheNumberThatMatters(unittest.TestCase):
    def test_it_counts_fixtures_with_both_sides_not_clubs(self):
        centre = [
            {'match_key': 'a', 'home_team_id': 1, 'away_team_id': 2},
            {'match_key': 'b', 'home_team_id': 1, 'away_team_id': 3},
            {'match_key': 'c', 'home_team_id': 2, 'away_team_id': 4},
        ]
        self.assertEqual(r.fixtures_with_both_ids(centre, {'1': {}, '2': {}}), 1)
        self.assertEqual(r.fixtures_with_both_ids(centre, {'1': {}, '2': {}, '3': {}}), 2)

    def test_the_rule_forbids_a_name_match(self):
        src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts',
                                'resolve_fotmob_team_ids.py'), encoding='utf-8').read()
        self.assertIn('No id is ever taken from a name that looks close', src)
        self.assertIn("status') not in ('verified', 'found')", src)
