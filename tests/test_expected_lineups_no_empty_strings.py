"""An empty string is not this document's way of saying "not known".

Owner 2026-12-09 15:12 Cairo (parent): the central guard on the published file flagged four `empty_string` cases on
the 13:03Z build - fixtures[31] and [32], both sides, `formation`. That build filled those two fixtures for the first
time and 365 sent `formation: ""`: it knew the XI and not the shape. `null` means "we do not know"; `""` means "we
know it is empty", which this builder never does, and a screen that builds a title from `formation` renders the second
as a blank line rather than as a missing shape.

The rule is on the builder, not on the two fields the guard happened to reach first: every text field this builder
takes from the source goes through `text()`, so the next payload that sends "" lands as null.
"""
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_expected_lineups as BEL  # noqa: E402

BUILDER = os.path.join(ROOT, 'scripts', 'build_expected_lineups.py')


def a_side(formation='4-2-3-1', team='فريق', name='لاعب'):
    pos_id = next(iter(BEL.POSITION))
    member = {'id': 1, 'athleteId': 2, 'statusText': 'starting', 'position': {'id': pos_id},
              'jerseyNumber': 7, 'yardFormation': {'fieldSide': 50, 'fieldLine': 10}}
    competitor = {'name': team, 'id': 9,
                  'lineups': {'formation': formation, 'status': 'مؤكد', 'hasFieldPositions': True,
                              'members': [member]}}
    members = [{'id': 1, 'name': name, 'athleteId': 2}]
    return BEL.side(competitor, members, None)


class TextIsNullOrAValue(unittest.TestCase):

    def test_empty_and_blank_are_null(self):
        self.assertIsNone(BEL.text(''))
        self.assertIsNone(BEL.text('   '))
        self.assertIsNone(BEL.text('\n\t'))
        self.assertIsNone(BEL.text(None))

    def test_a_real_value_comes_through_untouched(self):
        self.assertEqual(BEL.text('4-2-3-1'), '4-2-3-1')
        self.assertEqual(BEL.text('الدوري المصري'), 'الدوري المصري')

    def test_a_non_string_is_left_alone(self):
        # a caller that hands this a number or a dict made a different mistake; this helper does not hide it
        self.assertEqual(BEL.text(0), 0)
        self.assertEqual(BEL.text({'a': 1}), {'a': 1})


class TheSideItBuildsCarriesNullNotBlank(unittest.TestCase):

    def test_a_source_that_knows_the_eleven_and_not_the_shape(self):
        # the exact shape of the 13:03Z build: an XI and formation ""
        lineup, how = a_side(formation='')
        self.assertEqual(how, BEL.XI_PARSED)
        self.assertIsNone(lineup['formation'])
        self.assertEqual(len(lineup['starters']), 1)

    def test_a_real_formation_survives(self):
        lineup, _ = a_side(formation='3-4-3')
        self.assertEqual(lineup['formation'], '3-4-3')

    def test_an_empty_team_name_is_null_too(self):
        lineup, _ = a_side(team='')
        self.assertIsNone(lineup['team_name_ar'])

    def test_an_empty_player_name_is_null_too(self):
        lineup, _ = a_side(name='')
        self.assertIsNone(lineup['starters'][0]['name_ar'])


class NoTextFieldIsAssignedStraightFromTheSource(unittest.TestCase):

    def test_the_builder_has_no_un_normalised_text_assignment(self):
        # a source-level pin, because a new field added tomorrow will not be covered by the three tests above
        with open(BUILDER, encoding='utf-8') as fh:
            src = fh.read()
        raw = re.findall(r"'(\w+)':\s*\(?\w+ or \{\}\)?\.get\('[a-zA-Z_]+'\)", src)
        # team_id is a number, not a text field: an empty string cannot arrive there and text() would be the wrong tool
        raw = [f for f in raw if f != 'team_id']
        self.assertEqual(raw, [], 'these fields skip text(): %s' % raw)
        for field in ('formation', 'team_name_ar', 'name_ar', 'competition_ar', 'home_name_ar', 'away_name_ar'):
            self.assertIn("'%s': text(" % field, src, '%s is not normalised' % field)


if __name__ == '__main__':
    unittest.main()
