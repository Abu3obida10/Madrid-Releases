#!/usr/bin/env python3
"""A team block never publishes an Arabic name built by rule.

The rule the details feed already holds for a coach, a referee and a ground, applied to the block that carries a
club's squad: Arabic when a source states it, the Latin name otherwise, and no third thing.

Measured on the published tree 2026-12-11: 404 of 410 blocks carried 8,673 names stamped `generated` - 7,144 in
`players`/`stars`/the coach and 1,529 inside `top_players`, which a walk over the two lists alone does not reach.
Every one of those 404 blocks was read before 2026-12-10T15:29Z, the commit that closed the generator, so nothing
in the lane produces them any more; the files are old, and the next write of a file must not carry the value on.

«سامي إيلسوداني» for Samy Elsoudany is the case: a name that does not exist, printed in the type a reader takes for
the name the source published.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

import build_match_details as D  # noqa: E402


def block():
    return {
        'team_id': 101745,
        'name_latin': 'Ghazl El Mahalla',
        'players': [{'name_latin': 'Mahmoud Alaa', 'name_ar': 'محمود علاء', 'name_ar_source': 'curated'},
                    {'name_latin': 'Ahmed Gamal', 'name_ar': 'أحمد غامال', 'name_ar_source': 'generated',
                     'name_ar_country': 'Egypt'}],
        'stars': [{'name_latin': 'Abdelrahman Medhat', 'name_ar': 'عبدالرحمن مدحت', 'name_ar_source': '365scores'}],
        'top_players': {'by_rating': [{'name_latin': 'Samy Elsoudany', 'name_ar': 'سامي إيلسوداني',
                                       'name_ar_source': 'generated'}]},
        'coach': {'name_latin': 'Samy Elsoudany', 'name_ar': 'سامي إيلسوداني', 'name_ar_source': 'generated'},
    }


class NoRuleBuiltArabicInATeamBlock(unittest.TestCase):
    def test_a_generated_name_is_withdrawn_and_says_why(self):
        doc = block()
        self.assertEqual(D.scrub_team_block_names(doc), 3)
        row = doc['players'][1]
        self.assertIsNone(row['name_ar'])
        self.assertEqual(row['name_ar_source'], 'missing')
        self.assertIn('not_stated_by_sources', row['name_ar_absent'])
        self.assertNotIn('name_ar_country', row)

    def test_the_coach_and_top_players_are_reached_too(self):
        doc = block()
        D.scrub_team_block_names(doc)
        self.assertIsNone(doc['coach']['name_ar'])
        self.assertIsNone(doc['top_players']['by_rating'][0]['name_ar'])

    def test_a_name_a_source_stated_is_never_touched(self):
        doc = block()
        D.scrub_team_block_names(doc)
        self.assertEqual(doc['players'][0]['name_ar'], 'محمود علاء')
        self.assertEqual(doc['players'][0]['name_ar_source'], 'curated')
        self.assertEqual(doc['stars'][0]['name_ar'], 'عبدالرحمن مدحت')
        self.assertEqual(doc['stars'][0]['name_ar_source'], '365scores')

    def test_a_block_with_nothing_generated_is_unchanged(self):
        doc = {'players': [{'name_latin': 'Zizo', 'name_ar': None, 'name_ar_source': 'missing'}]}
        before = repr(doc)
        self.assertEqual(D.scrub_team_block_names(doc), 0)
        self.assertEqual(repr(doc), before)


if __name__ == '__main__':
    unittest.main()
