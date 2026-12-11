"""A match-table row with no ys_team_id still takes the decided name, through the source's competitor id.

Owner 2026-12-11: two `بودو جليمت` rows carried `ys_team_id: null` and `source_competitor_id: 1978`, a competitor
`ys_365_crosswalk.json` already maps to ys:8402, where `data/team_names.json` says `بودو/جليمت`. The pass read only
`ys_team_id`, so the row kept the page's spelling while the decision and the bridge both existed.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import feed_stamp  # noqa: E402


def _doc(*rows):
    return {'tables': [{'fetched_at': '2026-12-10T12:00:54Z', 'rows': list(rows)}]}


class ATableRowWithNoYsIdTakesTheDecidedName(unittest.TestCase):
    def test_a_row_with_no_id_falls_back_to_the_competitor_id(self):
        doc = _doc({'name_ar': 'بودو جليمت', 'ys_team_id': None, 'source_competitor_id': '1978'})
        changed, stamped, touched = feed_stamp.reapply_team_names_on_tables(doc)
        row = doc['tables'][0]['rows'][0]
        self.assertEqual(row['name_ar'], 'بودو/جليمت')
        self.assertEqual(row['name_ar_from_source'], 'بودو جليمت')
        self.assertEqual(changed, 1)

    def test_an_unknown_competitor_id_is_left_alone(self):
        doc = _doc({'name_ar': 'الاتحاد', 'ys_team_id': None, 'source_competitor_id': '999999'})
        changed, _stamped, _touched = feed_stamp.reapply_team_names_on_tables(doc)
        self.assertEqual(doc['tables'][0]['rows'][0]['name_ar'], 'الاتحاد')
        self.assertEqual(changed, 0)

    def test_a_row_that_already_carries_the_decision_is_not_touched(self):
        doc = _doc({'name_ar': 'بودو/جليمت', 'ys_team_id': None, 'source_competitor_id': '1978'})
        changed, _stamped, _touched = feed_stamp.reapply_team_names_on_tables(doc)
        self.assertEqual(changed, 0)


if __name__ == '__main__':
    unittest.main()
