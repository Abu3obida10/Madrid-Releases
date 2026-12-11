#!/usr/bin/env python3
"""A team block keeps the name it has: a rule-built spelling is counted, never withdrawn.

This file asserted the opposite for a few hours on 2026-12-11, and the parent reversed it the same evening: 7,466
names changing their letters is a change the user sees and nobody asked for, and a slightly wrong Arabic beside a
player is the lesser defect next to a Latin name inside an Arabic row. A name with no decision in the map stays
exactly as it is, and the count is the map's worklist.

What survives from the earlier rule is the part that was right: a name a source states is never touched, and the
count has to reach every place a name can sit - `players`, `stars`, `top_players`, the coach - because a walk over
the two lists alone missed 1,529 of them.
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


class ARuleBuiltNameIsLeftInPlaceAndCounted(unittest.TestCase):
    def test_a_generated_name_keeps_its_arabic_and_its_stamp(self):
        doc = block()
        before = repr(doc)
        self.assertEqual(D.count_rule_built_names(doc), 3)
        self.assertEqual(repr(doc), before, 'counting a name must not change it')

    def test_the_coach_and_top_players_are_counted_too(self):
        doc = block()
        self.assertEqual(D.count_rule_built_names(doc), 3)
        self.assertEqual(doc['coach']['name_ar_source'], 'generated')
        self.assertEqual(doc['top_players']['by_rating'][0]['name_ar_source'], 'generated')

    def test_a_name_a_source_stated_is_not_counted(self):
        doc = block()
        D.count_rule_built_names(doc)
        self.assertEqual(doc['players'][0]['name_ar'], 'محمود علاء')
        self.assertEqual(doc['players'][0]['name_ar_source'], 'curated')
        self.assertEqual(doc['stars'][0]['name_ar'], 'عبدالرحمن مدحت')
        self.assertEqual(doc['stars'][0]['name_ar_source'], '365scores')

    def test_a_block_with_nothing_generated_counts_zero(self):
        doc = {'players': [{'name_latin': 'Zizo', 'name_ar': None, 'name_ar_source': 'missing'}]}
        before = repr(doc)
        self.assertEqual(D.count_rule_built_names(doc), 0)
        self.assertEqual(repr(doc), before)


class ARebuildKeepsTheSpellingTheFileAlreadyHad(unittest.TestCase):
    """Not scrubbing was not enough: a block rebuilt from the page has no Arabic for a name the map does not hold,
    so the next read of a file wiped every generated name it had - 7,376 of them, an hour after the rule was set."""

    def _prev(self):
        return {'team_id': 1, 'players': [
            {'player_id': 11, 'name_latin': 'Samy Elsoudany', 'name_ar': 'سامي إيلسوداني',
             'name_ar_source': 'generated', 'name_ar_country': 'Egypt'},
            {'player_id': 12, 'name_latin': 'Mahmoud Alaa', 'name_ar': 'محمود علاء', 'name_ar_source': 'curated'},
        ]}

    def _fresh(self):
        return {'team_id': 1, 'players': [
            {'player_id': 11, 'name_latin': 'Samy Elsoudany', 'name_ar': None, 'name_ar_source': 'missing'},
            {'player_id': 12, 'name_latin': 'Mahmoud Alaa', 'name_ar': 'محمود علاء', 'name_ar_source': 'curated'},
            {'player_id': 13, 'name_latin': 'Nobody At All', 'name_ar': None, 'name_ar_source': 'missing'},
        ]}

    def test_the_generated_spelling_comes_back(self):
        doc = self._fresh()
        self.assertEqual(D.carry_rule_built_names(doc, self._prev()), 1)
        row = doc['players'][0]
        self.assertEqual(row['name_ar'], 'سامي إيلسوداني')
        self.assertEqual(row['name_ar_source'], 'generated')
        self.assertIn('previous block', row['name_ar_carried'])
        self.assertEqual(row['name_ar_country'], 'Egypt')

    def test_nothing_is_invented_for_a_name_the_previous_file_did_not_have(self):
        doc = self._fresh()
        D.carry_rule_built_names(doc, self._prev())
        self.assertIsNone(doc['players'][2]['name_ar'])
        self.assertEqual(doc['players'][2]['name_ar_source'], 'missing')

    def test_a_name_a_source_states_is_not_replaced_by_a_carried_one(self):
        doc = self._fresh()
        doc['players'][0].update({'name_ar': 'سامي الصوداني', 'name_ar_source': 'curated'})
        self.assertEqual(D.carry_rule_built_names(doc, self._prev()), 0)
        self.assertEqual(doc['players'][0]['name_ar'], 'سامي الصوداني')

    def test_a_block_with_no_previous_file_is_left_alone(self):
        doc = self._fresh()
        self.assertEqual(D.carry_rule_built_names(doc, None), 0)
        self.assertIsNone(doc['players'][0]['name_ar'])


if __name__ == '__main__':
    unittest.main()
