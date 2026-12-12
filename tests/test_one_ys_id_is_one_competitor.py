"""One ys id carried two clubs, and the row under the wrong one looked exactly like a right row.

Measured on the served match_table.json 2026-12-12: 322 ys ids against 324 competitor ids, and two ys ids held two
competitor ids each - 165255 was تاي بورت (7769, bound by four catalogues) and إيه إس بورت (90291, bound by the
Arabic name alone); 101665 was الفيصلي of the Saudi league (8949, by name) and الفيصلي of the AFC Champions League 2
(8276, with no provenance). A name is not an identity, and a row credited to the wrong club is worse than a row with
no id, because the id is what every join follows.

The rule these tests hold: the strongest evidence keeps the id, a binding that rests on the Arabic name alone never
beats any other evidence, an equally weak tie leaves the id with nobody, a row that loses the id says why on itself
and loses a crest that came from that id, and the same competitor id in two tables is not a conflict at all.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'scripts'))

import build_match_table as BT  # noqa: E402

STRONG = ['crests_by_id.json', 'data/fotmob_team_ids.json', 'team_canon', 'team_crests.json']


def table(league_id, rows):
    return {'league_id': league_id, 'league_name_ar': 'league ' + league_id, 'rows': rows}


def row(name, ys, cid, bound_by=None, crest=None):
    r = {'name_ar': name, 'ys_team_id': ys, 'source_competitor_id': cid}
    if bound_by is not None:
        r['ys_team_id_bound_by'] = bound_by
    if crest is not None:
        r['crest'] = crest
    return r


class OneYsIdIsOneClub(unittest.TestCase):
    def test_the_stronger_binding_keeps_the_id(self):
        thai = row('تاي بورت', '165255', '7769', STRONG, 'https://imgs.ysscores.com/teams/150/6421692706877.png')
        asport = row('إيه إس بورت', '165255', '90291', ['arabic_name'])
        doc = {'tables': [table('623', [thai]), table('624', [asport])]}
        self.assertEqual(BT.enforce_one_cid_per_ys_id(doc, verbose=False), 1)
        self.assertEqual(thai['ys_team_id'], '165255')
        self.assertIsNone(asport['ys_team_id'])
        self.assertEqual(asport['name_ar'], 'إيه إس بورت', 'the row keeps the name its own source printed')
        self.assertEqual(asport['source_competitor_id'], '90291', 'and the id its own source printed')
        self.assertEqual(asport['ys_team_id_dropped']['kept_by'], '7769')
        self.assertEqual(asport['ys_team_id_dropped']['claimants'], ['7769', '90291'])
        self.assertNotIn('ys_team_id_bound_by', asport)

    def test_a_name_only_binding_loses_to_a_row_with_no_provenance_at_all(self):
        # The Saudi league's الفيصلي (8949) was bound by the Arabic name; the AFC Champions League 2's الفيصلي
        # (8276) carries no provenance. The name is the weaker claim, so it is the one that goes.
        saudi = row('الفيصلي', '101665', '8949', ['arabic_name'], 'https://imgs.ysscores.com/teams/64/x.png')
        afc = row('الفيصلي', '101665', '8276')
        doc = {'tables': [table('649', [saudi]), table('568', [afc])]}
        self.assertEqual(BT.enforce_one_cid_per_ys_id(doc, verbose=False), 1)
        self.assertEqual(afc['ys_team_id'], '101665')
        self.assertIsNone(saudi['ys_team_id'])
        self.assertIsNone(saudi['crest'], 'a crest that came from the ys id leaves with it')
        self.assertEqual(saudi['ys_team_id_dropped']['kept_by'], '8276')

    def test_an_equally_weak_tie_leaves_the_id_with_nobody(self):
        a = row('نادي', '555', '1', ['arabic_name'])
        b = row('نادي', '555', '2', ['arabic_name'])
        doc = {'tables': [table('10', [a]), table('11', [b])]}
        self.assertEqual(BT.enforce_one_cid_per_ys_id(doc, verbose=False), 2)
        self.assertIsNone(a['ys_team_id'])
        self.assertIsNone(b['ys_team_id'])
        self.assertIsNone(a['ys_team_id_dropped']['kept_by'])
        self.assertIn('same evidence', a['ys_team_id_dropped']['rule'])

    def test_the_same_competitor_id_in_two_tables_is_not_a_conflict(self):
        league = row('الأهلي', '777', '42', STRONG)
        cup = row('الأهلي', '777', '42', STRONG)
        doc = {'tables': [table('100', [league]), table('101', [cup])]}
        self.assertEqual(BT.enforce_one_cid_per_ys_id(doc, verbose=False), 0)
        self.assertEqual(league['ys_team_id'], '777')
        self.assertEqual(cup['ys_team_id'], '777')

    def test_a_crest_that_did_not_come_from_the_ys_id_stays(self):
        strong = row('تاي بورت', '165255', '7769', STRONG)
        other = row('إيه إس بورت', '165255', '90291', ['arabic_name'],
                    'https://imagecache.365scores.com/image/upload/v1/Competitors/90291')
        doc = {'tables': [table('623', [strong]), table('624', [other])]}
        BT.enforce_one_cid_per_ys_id(doc, verbose=False)
        self.assertEqual(other['crest'], 'https://imagecache.365scores.com/image/upload/v1/Competitors/90291')

    def test_a_row_with_no_competitor_id_is_left_alone(self):
        a = {'name_ar': 'نادي', 'ys_team_id': '555'}
        b = row('نادي', '555', '2', ['arabic_name'])
        doc = {'tables': [table('10', [a]), table('11', [b])]}
        BT.enforce_one_cid_per_ys_id(doc, verbose=False)
        self.assertEqual(a['ys_team_id'], '555')


if __name__ == '__main__':
    unittest.main()
