"""A side of `teams` that carries a crest and no club name says which of the three things left it nameless.

Owner 2026-12-12 (parent): «يا من المصدر، يا fallback من المركز وقت البناء، ولو الاتنين مش متاحين الصف يتعلّم إن
السبب `team_name_absent` مش إنه يخرج ساكت.»

Measured on the served tree at 2026-12-12T01:51Z: 77 sides carried a block with a crest and no name and no reason
anywhere. A silent key reads as a club with no coach rather than a club with no key, and the name is the key.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import build_match_details_feed as F

CREST = {'crest': 'https://example/crest.png', 'provenance': {'crest': {'source': 'x'}}}


class ABlockWithNoNameSaysWhy(unittest.TestCase):
    def test_a_row_with_no_team_id_says_that(self):
        doc = {'teams': {'home': dict(CREST)}}
        self.assertEqual(F.name_the_missing_team_name(doc, 'home', None, None), 1)
        why = doc['absent']['teams.home.name_latin']
        self.assertTrue(why.startswith('team_name_absent'))
        self.assertIn('no team id', why)

    def test_a_team_id_with_no_page_says_that(self):
        doc = {'teams': {'away': dict(CREST)}}
        F.name_the_missing_team_name(doc, 'away', 1234, None)
        self.assertIn('no club page was read', doc['absent']['teams.away.name_latin'])

    def test_a_page_that_states_no_name_says_that(self):
        doc = {'teams': {'home': dict(CREST)}}
        F.name_the_missing_team_name(doc, 'home', 1234, {'name_latin': None})
        self.assertIn('both state no name', doc['absent']['teams.home.name_latin'])

    def test_a_named_block_is_not_touched(self):
        doc = {'teams': {'home': {'name_latin': 'Preston North End', **CREST}}}
        self.assertEqual(F.name_the_missing_team_name(doc, 'home', None, None), 0)
        self.assertNotIn('absent', doc)

    def test_a_side_with_no_block_is_not_touched(self):
        doc = {'teams': {}}
        self.assertEqual(F.name_the_missing_team_name(doc, 'home', None, None), 0)


class TheNameComesOffTheTeamPageWhenTheProfileHasNone(unittest.TestCase):
    def test_the_team_page_names_the_club(self):
        tb = {'name_latin': 'Swansea City', 'source_url': 'https://www.fotmob.com/teams/10003',
              'read_at_utc': '2026-12-10T14:09:56Z'}
        info = F.team_info_block('home', '10003', {}, tb, {})
        self.assertEqual(info.get('name_latin'), 'Swansea City')
        self.assertEqual((info.get('provenance') or {}).get('name_latin', {}).get('read_at_utc'),
                         '2026-12-10T14:09:56Z')

    def test_the_club_profile_still_wins_when_it_has_one(self):
        cp = {'10003': {'name_latin': 'Swansea', 'read': {'source_url': 'u', 'read_at_utc': '2026-12-09T00:00:00Z'}}}
        tb = {'name_latin': 'Swansea City', 'read_at_utc': '2026-12-10T14:09:56Z'}
        info = F.team_info_block('home', '10003', cp, tb, {})
        self.assertEqual(info.get('name_latin'), 'Swansea')

    def test_a_club_with_neither_still_says_why(self):
        info = F.team_info_block('home', '10003', {}, {}, {'10003': {'crest': 'https://example/crest.png'}})
        doc = {'teams': {'home': info}}
        if info:
            F.name_the_missing_team_name(doc, 'home', '10003', {})
            self.assertIn('teams.home.name_latin', doc['absent'])


if __name__ == '__main__':
    unittest.main()
