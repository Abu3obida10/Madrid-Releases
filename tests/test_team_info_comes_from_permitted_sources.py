#!/usr/bin/env python3
"""The club block is built from permitted material and the guard names a banned source inside it."""
import importlib.util
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'scripts'))


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


guard = _load('guard_team_info', os.path.join(HERE, '..', 'scripts', 'check_team_info_names_a_permitted_source.py'))


class TheBlock(unittest.TestCase):

    def setUp(self):
        import build_match_details_feed as f
        self.f = f

    def _doc(self, form=True, scorer=True):
        doc = {'teams': {}, 'form': {}}
        if form:
            doc['form']['home'] = {'last5': [{'date': '2026-12-01', 'result': 'W'}], 'count': 5, 'source': 'match_center'}
        if scorer:
            doc['teams']['home'] = {'top_scorer': {'kind': 'competition_top', 'player': 'x', 'rank': 4}}
        return doc

    def test_the_block_carries_the_form_from_the_centre(self):
        b = self.f.team_numbers_block(self._doc(), {})
        self.assertEqual(len(b['home']['form']['last5']), 1)
        self.assertTrue(b['home']['form']['derived'])

    def test_the_scorer_list_is_not_called_the_club_top_scorer(self):
        b = self.f.team_numbers_block(self._doc(), {})
        self.assertIn('in_competition_top20', b['home'])
        self.assertNotIn('top_scorer', b['home'])
        self.assertNotIn('assists_leader', b['home'])

    def test_the_rating_is_a_named_absence_not_a_number(self):
        b = self.f.team_numbers_block(self._doc(), {})
        self.assertIn('not_permitted_source', b['absent_global']['team_rating'])
        self.assertNotIn('team_rating', b['home'])

    def test_no_block_at_all_when_nothing_is_known(self):
        self.assertIsNone(self.f.team_numbers_block({'teams': {}, 'form': {}}, {}))


class TheGuard(unittest.TestCase):

    def test_a_banned_source_inside_the_block_is_named(self):
        doc = {'match_key': 'k1', 'teamInfo': {'home': {'source_url': 'not_permitted_source'}}}
        self.assertIn('k1', guard.check(doc, 'k1'))
        self.assertIn('teamInfo.home', guard.check(doc, 'k1'))

    def test_a_fotmob_source_is_named(self):
        doc = {'teamInfo': {'away': {'source': 'FotMob team page'}}}
        self.assertIsNotNone(guard.check(doc))

    def test_a_permitted_block_passes(self):
        doc = {'teamInfo': {'home': {'form': {'derived': True, 'source': 'match_center'}}}}
        self.assertIsNone(guard.check(doc))


if __name__ == '__main__':
    unittest.main()
