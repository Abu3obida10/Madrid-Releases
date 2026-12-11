"""A league-table row under a merged entry takes the decided spelling like the drawn row beside it.

Owner 2026-12-11: six of the nine served rows still printing a spelling `data/team_names.json` had decided against
were copies under `merged_entries`, because the name pass walked only the top-level `tables`. The crosswalk pair and
the decided name both existed; the pass never reached the row.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_competition_tables as tables  # noqa: E402
import team_names  # noqa: E402

TABLE = {'687954': {'name': 'البنك الأهلي'}, '139526': {'name': 'بترول أسيوط'}}
DECIDED = {'50527': 'البنك الأهلي', '12254': 'بترول أسيوط'}


def _doc():
    drawn = {'tables': [{'rows': [{'source_competitor_id': '50527', 'name_ar': 'البنك الاهلي'}]}]}
    merged_rows = [{'source_competitor_id': '50527', 'name_ar': 'البنك الاهلي'},
                   {'source_competitor_id': '12254', 'name_ar': 'بترول اسيوط'},
                   {'source_competitor_id': '8239', 'name_ar': 'النادي الأفريقي'}]
    drawn['merged_entries'] = {'الدوري المصري': {'tables': [{'rows': merged_rows}]}}
    return {'competitions': {'دوري ORA': drawn}}


class AMergedEntryTakesTheDecidedName(unittest.TestCase):
    def setUp(self):
        self.real = team_names.by_competitor
        team_names.by_competitor = lambda table=None: dict(DECIDED)

    def tearDown(self):
        team_names.by_competitor = self.real

    def test_a_row_under_a_merged_entry_is_rewritten(self):
        doc = _doc()
        fixed, other, unknown = tables.decide_standings_names(doc)
        rows = doc['competitions']['دوري ORA']['merged_entries']['الدوري المصري']['tables'][0]['rows']
        self.assertEqual(rows[0]['name_ar'], 'البنك الأهلي')
        self.assertEqual(rows[1]['name_ar'], 'بترول أسيوط')
        self.assertEqual(fixed, 3)          # the drawn row and the two merged rows
        self.assertEqual(unknown, 1)        # 8239 has no crosswalk pair

    def test_a_row_with_no_pair_is_left_as_the_source_printed_it(self):
        doc = _doc()
        tables.decide_standings_names(doc)
        rows = doc['competitions']['دوري ORA']['merged_entries']['الدوري المصري']['tables'][0]['rows']
        self.assertEqual(rows[2]['name_ar'], 'النادي الأفريقي')


if __name__ == '__main__':
    unittest.main()
