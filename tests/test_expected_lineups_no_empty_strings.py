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
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_expected_lineups as BEL  # noqa: E402

BUILDER = os.path.join(ROOT, 'scripts', 'build_expected_lineups.py')


def a_side(formation='4-2-3-1', team='فريق', name='لاعب', blank_one=False):
    """A complete eleven, because a side publishes only as one (owner 2026-12-15: eleven or nothing).

    `blank_one` gives the last man an empty name, which is the case these tests are about: he is not printed at all,
    so the side is ten named men and is not published as a sheet.
    """
    pos_id = next(iter(BEL.POSITION))
    rows = [{'id': i, 'athleteId': 100 + i, 'statusText': 'starting', 'position': {'id': pos_id},
             'jerseyNumber': i, 'yardFormation': {'fieldSide': 50, 'fieldLine': 10}} for i in range(1, 12)]
    competitor = {'name': team, 'id': 9,
                  'lineups': {'formation': formation, 'status': 'مؤكد', 'hasFieldPositions': True,
                              'members': rows}}
    roster = [{'id': i, 'name': ('' if (blank_one and i == 11) else name), 'athleteId': 100 + i}
              for i in range(1, 12)]
    return BEL.side(competitor, roster, None)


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
        self.assertEqual(len(lineup['starters']), 11)

    def test_a_real_formation_survives(self):
        lineup, _ = a_side(formation='3-4-3')
        self.assertEqual(lineup['formation'], '3-4-3')

    def test_an_empty_team_name_is_null_too(self):
        lineup, _ = a_side(team='')
        self.assertIsNone(lineup['team_name_ar'])

    def test_an_empty_player_name_is_never_printed(self):
        # every name empty: no man on this side can be drawn, so the side is not a sheet at all
        lineup, how = a_side(name='')
        self.assertIsNone(lineup)
        self.assertEqual(how, 'partial_sheet:0')

    def test_one_empty_name_makes_the_side_ten_men_and_not_a_sheet(self):
        # 2026-12-15 (parent, this lane): a man with no name in either script is not printed, and ten named men is
        # not an eleven - the row says so instead of drawing a pitch with a blank shirt on it
        lineup, how = a_side(blank_one=True)
        self.assertIsNone(lineup)
        self.assertEqual(how, 'partial_sheet:10')


def every_string(node, path=''):
    """(path, value) for every string in a built document, so a rule can be held over the whole of it."""
    if isinstance(node, dict):
        for k, v in node.items():
            for got in every_string(v, '%s.%s' % (path, k) if path else str(k)):
                yield got
    elif isinstance(node, list):
        for i, v in enumerate(node):
            for got in every_string(v, '%s[%d]' % (path, i)):
                yield got
    elif isinstance(node, str):
        yield path, node


class NoTextValueInTheBuiltDocumentIsEmpty(unittest.TestCase):
    """The behaviour the source pin was standing in for, measured where it hurts: on the built rows.

    Owner 2026-12-16 (parent 19:55 Cairo): the test this replaces asserted the literal `'name_ar': text(` appears in
    the builder's source - a shape, not a result. The field it named is normalised harder than `text()` alone: the
    builder reads `raw = text(a.get('name'))` and then throws it away unless the script is Arabic, so a Latin name
    never reaches a field whose name ends in `_ar`. A pin on the line shape said "not normalised" about a value that
    is normalised twice. These tests ask the built side instead.
    """

    def test_a_blank_formation_is_not_published_as_an_empty_string(self):
        lineup, how = a_side(formation='')
        self.assertIsNotNone(lineup, 'a side with a blank formation and eleven named men is still a side')
        self.assertIsNone(lineup.get('formation'))
        empty = [(path, v) for path, v in every_string(lineup) if v == '']
        self.assertEqual(empty, [], 'the built side carries empty strings: %s' % empty)

    def test_a_blank_team_name_is_null_not_empty(self):
        lineup, _ = a_side(team='')
        self.assertIsNone(lineup.get('team_name_ar'))

    def test_a_side_of_nameless_men_is_not_published_at_all(self):
        # eleven men with no name are not eleven names: the side is dropped, which is the builder's own rule
        lineup, how = a_side(name='')
        self.assertIsNone(lineup)
        self.assertTrue(str(how).startswith('partial_sheet'), how)

    def test_a_blank_player_name_is_not_published_at_all(self):
        lineup, how = a_side(blank_one=True)
        self.assertTrue(str(how).startswith('partial_sheet'), how)
        for path, v in every_string(lineup or {}):
            self.assertNotEqual(v, '', '%s is an empty string' % path)

    def test_a_latin_name_never_lands_in_an_arabic_field(self):
        # owner 19:55 Cairo: "name_ar بحروف لاتيني -> None. دي القاعدة اللي الكود بيعملها ومحدش بيقيسها"
        lineup, _ = a_side(name='Mostafa Shoubir')
        for p in lineup.get('starters') or []:
            self.assertIsNone(p.get('name_ar'), 'a Latin name reached name_ar')
            self.assertEqual(p.get('name_latin'), 'Mostafa Shoubir')
            self.assertEqual(p.get('name_ar_source'), 'latin',
                             'a row with no Arabic name says where its spelling came from')

    def test_an_arabic_name_stays_in_the_arabic_field(self):
        lineup, _ = a_side(name='محمد صلاح')
        p = (lineup.get('starters') or [{}])[0]
        self.assertEqual(p.get('name_ar'), 'محمد صلاح')
        self.assertIsNone(p.get('name_latin'))

    def test_no_string_anywhere_in_a_document_of_these_sides_is_empty(self):
        home, _ = a_side(formation='', team='')
        away, _ = a_side(name='محمد صلاح')
        doc = {'schema': 'expected-lineups/1', 'fixtures': [{'match_key': 'k', 'home': home, 'away': away,
                                                             'reason_ar': None, 'state': 'both'}]}
        empty = [(path, v) for path, v in every_string(doc) if v == '']
        self.assertEqual(empty, [], 'empty strings in the document: %s' % empty)


if __name__ == '__main__':
    unittest.main()
