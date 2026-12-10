"""A standings row carries the decided team name, and says how old its table is.

match_table.json printed 19 rows with a name `data/team_names.json` had already decided against, and the builder did
apply the decision to the rows it rebuilds - so the wrong rows were the ones in tables it never rebuilds. Nine of the
twenty-eight tables carry no `fetched_at` at all and date from 2026-12-05.

Correcting the name alone would have made those rows look current. So the pass at save time does both: it writes the
decided name, and it stamps the row with `table_built_at` from its own table's `fetched_at` - null when the table has
none. A corrected name on a dead table still says the table is dead.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import feed_stamp  # noqa: E402
import team_names  # noqa: E402

DECIDED_ID = '10189'  # the repo's own decision: شالكة, against a file that printed شالكه


def _decided():
    e = team_names.load().get(DECIDED_ID)
    return (e.get('name') if isinstance(e, dict) else e) or None


def _doc(fetched_at, printed):
    return {'tables': [{'league_id': '48', 'fetched_at': fetched_at,
                        'rows': [{'rank': 1, 'ys_team_id': DECIDED_ID, 'name_ar': printed}]}]}


class TheStandingsRowCarriesTheDecisionAndItsTablesAge(unittest.TestCase):
    def test_a_table_with_no_build_time_still_gets_the_decided_name(self):
        doc = _doc(None, 'شالكه')
        changed, stamped = feed_stamp.reapply_team_names_on_tables(doc)
        row = doc['tables'][0]['rows'][0]
        self.assertEqual(changed, 1)
        self.assertEqual(stamped, 1)
        self.assertEqual(row['name_ar'], _decided())
        self.assertEqual(row['name_ar_from_source'], 'شالكه')

    def test_a_table_with_no_build_time_says_so_on_the_row(self):
        doc = _doc(None, 'شالكه')
        feed_stamp.reapply_team_names_on_tables(doc)
        self.assertIn('table_built_at', doc['tables'][0]['rows'][0])
        self.assertIsNone(doc['tables'][0]['rows'][0]['table_built_at'])

    def test_a_built_table_carries_its_build_time(self):
        doc = _doc('2026-12-10T09:30:44Z', 'شالكه')
        feed_stamp.reapply_team_names_on_tables(doc)
        self.assertEqual(doc['tables'][0]['rows'][0]['table_built_at'], '2026-12-10T09:30:44Z')

    def test_a_row_already_right_is_left_alone(self):
        doc = _doc('2026-12-10T09:30:44Z', _decided())
        changed, _ = feed_stamp.reapply_team_names_on_tables(doc)
        row = doc['tables'][0]['rows'][0]
        self.assertEqual(changed, 0)
        self.assertNotIn('name_ar_from_source', row)
        self.assertEqual(row['name_ar'], _decided())

    def test_a_second_pass_changes_nothing(self):
        doc = _doc(None, 'شالكه')
        feed_stamp.reapply_team_names_on_tables(doc)
        changed, stamped = feed_stamp.reapply_team_names_on_tables(doc)
        self.assertEqual((changed, stamped), (0, 1))

    def test_a_row_with_no_team_id_keeps_its_name(self):
        doc = {'tables': [{'fetched_at': None, 'rows': [{'rank': 1, 'ys_team_id': None, 'name_ar': 'شالكه'}]}]}
        changed, _ = feed_stamp.reapply_team_names_on_tables(doc)
        self.assertEqual(changed, 0)
        self.assertEqual(doc['tables'][0]['rows'][0]['name_ar'], 'شالكه')

    def test_another_document_is_not_touched(self):
        self.assertIsNone(feed_stamp.reapply_team_names_on_tables({'matches': []}))
        self.assertIsNone(feed_stamp.reapply_team_names_on_tables(None))
        self.assertIsNone(feed_stamp.reapply_team_names_on_tables({'tables': [{'rows': [{'rank': 1}]}]}))


if __name__ == '__main__':
    unittest.main()
