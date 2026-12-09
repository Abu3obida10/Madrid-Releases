"""The export carries the line the published file names.

Owner 2026-12-09 14:35 Cairo (parent): `line` and `line_source` are written into expected_lineups.json, and the
export is built from the same players - so the export must carry them too. A field present in one file and absent
from the other makes two readers disagree about the same eleven.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import export_lineups as E  # noqa: E402


def player(**kw):
    p = {'player_id': 1, 'name_latin': 'p', 'name_ar': 'لاعب', 'position': 'DF', 'x': 50, 'y': 25}
    p.update(kw)
    return p


class TheExportNamesTheLine(unittest.TestCase):
    def test_the_two_fields_are_in_the_carried_set(self):
        self.assertIn('line', E.PLAYER_FIELDS)
        self.assertIn('line_source', E.PLAYER_FIELDS)

    def test_a_measured_line_travels_with_its_provenance(self):
        out = E.side_block({'team_name_ar': 'فريق', 'starters': [player(line=2, line_source='computed_y')]})
        self.assertEqual(out['starters'][0]['line'], 2)
        self.assertEqual(out['starters'][0]['line_source'], 'computed_y')

    def test_a_side_whose_bands_do_not_match_its_formation_gets_no_row_either(self):
        # the case the owner named: line is null because the bands do not match the formation, so row_index must be
        # null with it. The coordinate is present and good, and it is deliberately not used.
        out = E.side_block({'team_name_ar': 'فريق',
                            'starters': [player(line=None, line_source=None), player(player_id=2, y=75)]})
        self.assertIsNone(out['starters'][0]['row_index'])
        self.assertIsNone(out['starters'][0]['row_label_ar'])
        self.assertIsNone(out['starters'][1]['row_index'])

    def test_row_index_is_the_line_plus_one_and_nothing_else(self):
        out = E.side_block({'team_name_ar': 'فريق',
                            'starters': [player(line=0, line_source='computed_y'),
                                         player(line=4, line_source='computed_y')]})
        self.assertEqual([p['row_index'] for p in out['starters']], [1, 5])
        self.assertEqual([p['row_label_ar'] for p in out['starters']], ['الصف الأول', 'الصف الخامس'])

    def test_a_side_without_a_line_carries_null_and_not_a_missing_key(self):
        out = E.side_block({'team_name_ar': 'فريق', 'starters': [player(line=None, line_source=None)]})
        self.assertIn('line', out['starters'][0])
        self.assertIsNone(out['starters'][0]['line'])
        self.assertIsNone(out['starters'][0]['line_source'])


if __name__ == '__main__':
    unittest.main()
