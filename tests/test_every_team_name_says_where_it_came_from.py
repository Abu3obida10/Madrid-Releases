"""Every row that publishes a team name says where the name came from.

Owner 2026-12-15 (parent 19:56 Cairo). Measured on the published centre at `updated_at 2026-12-15T17:51:51Z`: 860
rows, 860 with a team name, and `team_name_provenance` did not exist - while `competition_ar_provenance` answered the
same question on 860 of 860. So "where did this name come from" had no answer on any row.

These cases pin the field and the guard: the four writers are told apart, a row with a name and no id is `unrecorded`
rather than guessed, and the guard fails on a gap by row and passes on a clean file.
"""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_match_center as B  # noqa: E402
import check_team_name_provenance as G  # noqa: E402

TABLE = {
    '101745': {'name_ar': 'الأهلي المصري'},
    '102049': {'name_ar': 'الرجاء الرياضي'},
}


def row(**kw):
    base = {'match_key': '2026-12-20|16:00|ys:102049|ys:101745', 'home_ar': 'الرجاء الرياضي',
            'away_ar': 'الأهلي المصري', 'home_team_id': '102049', 'away_team_id': '101745'}
    base.update(kw)
    return base


class TheNameSaysWhereItCameFrom(unittest.TestCase):
    def test_a_decided_name_says_the_table_decided_it(self):
        rows = [row()]
        B.mark_team_name_provenance(rows, table=TABLE)
        self.assertEqual(rows[0]['team_name_provenance']['source'], 'team_names')
        self.assertEqual(rows[0]['team_name_provenance']['source_label'], 'data/team_names.json')
        self.assertEqual(sorted(rows[0]['team_name_provenance']['team_ids']), ['101745', '102049'])

    def test_an_id_the_table_does_not_decide_is_carried_and_says_so(self):
        rows = [row(home_team_id='999', away_team_id='998', match_key='2026-12-20|16:00|ys:999|ys:998')]
        B.mark_team_name_provenance(rows, table=TABLE)
        prov = rows[0]['team_name_provenance']
        self.assertEqual(prov['source'], 'carried')
        self.assertIn('no decided row', prov['reason'])

    def test_a_name_with_no_id_is_unrecorded_not_guessed(self):
        rows = [{'match_key': 'postponed', 'home_ar': 'فريق', 'away_ar': 'فريق تاني'}]
        B.mark_team_name_provenance(rows, table=TABLE)
        prov = rows[0]['team_name_provenance']
        self.assertEqual(prov['source'], 'unrecorded')
        self.assertIn('no team id', prov['reason'])

    def test_a_row_with_no_name_gets_no_provenance(self):
        rows = [{'match_key': 'x', 'home_ar': None, 'away_ar': None}]
        B.mark_team_name_provenance(rows, table=TABLE)
        self.assertNotIn('team_name_provenance', rows[0])

    def test_the_ids_are_read_out_of_the_key_when_the_row_has_no_id_field(self):
        rows = [{'match_key': '2026-12-20|16:00|ys:102049|ys:101745', 'home_ar': 'الرجاء الرياضي',
                 'away_ar': 'الأهلي المصري'}]
        B.mark_team_name_provenance(rows, table=TABLE)
        self.assertEqual(rows[0]['team_name_provenance']['source'], 'team_names')


class TheGuardFailsOnAGap(unittest.TestCase):
    def run_guard(self, doc):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'match_center.json')
            with open(path, 'w', encoding='utf-8') as fh:
                json.dump(doc, fh, ensure_ascii=False)
            return G.main(['--path', path])

    def test_a_named_row_without_a_source_fails_and_is_named(self):
        doc = {'matches': [row(team_name_provenance={'source': 'team_names'}), row(match_key='k2')]}
        self.assertEqual(1, self.run_guard(doc))

    def test_a_clean_file_passes(self):
        doc = {'matches': [row(team_name_provenance={'source': 'team_names'})]}
        self.assertEqual(0, self.run_guard(doc))

    def test_a_source_with_no_name_fails(self):
        doc = {'matches': [{'match_key': 'k', 'home_ar': None, 'away_ar': None,
                            'team_name_provenance': {'source': 'team_names'}}]}
        self.assertEqual(1, self.run_guard(doc))


if __name__ == '__main__':
    unittest.main()
