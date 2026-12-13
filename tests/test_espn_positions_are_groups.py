"""An ESPN sheet must carry the tree's four position groups, and keep ESPN's own word beside them.

Owner 2026-12-13 (parent 11:20): the lane wrote ESPN's formation abbreviation into `position` ('CD-L', 'AM-R'),
which no reader here groups, so a team whose recent sheets were ESPN's had no group for any starter and its
predicted XI could not be fielded into a shape. Measured on the published tree before the fix: 157 of 731 sides
carried a formation label against 720 of 721 in the file published twelve hours earlier.
"""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import normalise_espn_positions as N  # noqa: E402
import write_espn_lineups as W  # noqa: E402


class AnEspnPositionBecomesAGroup(unittest.TestCase):
    def test_the_abbreviations_espn_sends_map_to_the_four_groups(self):
        for value, group in (('G', 'GK'), ('CD-L', 'DF'), ('CD-R', 'DF'), ('LB', 'DF'), ('RB', 'DF'),
                             ('SW', 'DF'), ('DM', 'MF'), ('CM-L', 'MF'), ('AM', 'MF'), ('AM-R', 'MF'),
                             ('LM', 'MF'), ('RM', 'MF'), ('F', 'FW'), ('CF-L', 'FW'), ('RF', 'FW')):
            self.assertEqual(W.position_group(value), group, value)

    def test_a_group_is_left_as_a_group(self):
        for value in ('GK', 'DF', 'MF', 'FW'):
            self.assertEqual(W.position_group(value), value)

    def test_an_unknown_word_is_not_guessed(self):
        self.assertIsNone(W.position_group('XYZ'))
        self.assertIsNone(W.position_group(None))

    def test_the_row_keeps_the_sources_own_word(self):
        row = W.player_row({'athlete_id': 1, 'jersey': '9', 'name_latin': 'x', 'position': 'CF-L'})
        self.assertEqual(row['position'], 'FW')
        self.assertEqual(row['position_source_value'], 'CF-L')


class TheRepairIsIdempotent(unittest.TestCase):
    def doc(self, position='CD-R'):
        return {'lineup_source': 'espn',
                'home': {'starters': [{'position': position}], 'bench': [{'position': None}]},
                'away': {'starters': [{'position': position}], 'bench': []}}

    def test_an_espn_shard_is_repaired(self):
        doc = self.doc()
        changed, rows, unknown = N.fix(doc)
        self.assertEqual((changed, rows, unknown), (2, 2, 1))
        self.assertEqual(doc['home']['starters'][0]['position'], 'DF')

    def test_a_second_run_changes_nothing(self):
        doc = self.doc()
        N.fix(doc)
        changed, rows, unknown = N.fix(doc)
        self.assertEqual(changed, 0)


class OnlyEspnShardsAreTouched(unittest.TestCase):
    def test_another_sources_shard_is_left_alone(self):
        with tempfile.TemporaryDirectory() as root:
            path = os.path.join(root, 'a.json')
            with open(path, 'w', encoding='utf-8') as f:
                json.dump({'lineup_source': '365scores',
                           'home': {'starters': [{'position': 'CD-L'}]}, 'away': {'starters': []}}, f)
            N.main(['--write', '--lineups', root])
            with open(path, encoding='utf-8') as f:
                self.assertEqual(json.load(f)['home']['starters'][0]['position'], 'CD-L')


if __name__ == '__main__':
    unittest.main()
