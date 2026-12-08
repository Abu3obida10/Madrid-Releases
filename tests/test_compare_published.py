"""The cross-check matches teams by id, not by the name a screen shows.

Owner 2026-12-08 (main): competition_standings.json carried agrees false with diff_n 57 for c365:1, and 10 of those
57 were rows "not in the published table" that were the same clubs under another spelling (بريستول سيتي against
بريستول, كيو بي آر against كوينز بارك رينجرز). The two id spaces are joined by ys_365_crosswalk.json, so a name is
never the reason two rows are called different.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import build_competition_tables as B  # noqa: E402

FIELDS = {'points': 10, 'played': 18, 'won': 3, 'drawn': 1, 'lost': 0,
          'goals_for': 8, 'goals_against': 4}


def row(name, cid, **kw):
    r = dict(FIELDS)
    r.update(kw)
    r['name_ar'] = name
    r['source_competitor_id'] = cid
    return r


def ref_row(name, ys, **kw):
    r = dict(FIELDS)
    r.update(kw)
    r['name_ar'] = name
    r['ys_team_id'] = ys
    return r


def call(mine, ref_rows, ys_to_365=None):
    tables = [{'kind': 'league', 'row_count': len(mine), 'rows': mine}]
    reftable = {'league_id': '48', 'rows': ref_rows}
    return B.compare_published('الدوري', tables, {}, {'48': reftable}, {'الدوري': {'league_id': '48'}},
                               ys_to_365=ys_to_365)


class T(unittest.TestCase):
    def test_two_spellings_of_one_club_are_the_same_row(self):
        # our row and the reference row carry different Arabic spellings; the ids say they are one team
        out = call([row('بريستول سيتي', '11')], [ref_row('بريستول', '100')], {'100': '11'})
        self.assertEqual(out['compared_by'], {'id': 1, 'name': 0, 'unmatched': 0})
        self.assertEqual(out['diff_n'], 0)
        self.assertTrue(out['agrees'])

    def test_a_real_value_difference_is_still_a_difference(self):
        out = call([row('أ', '11', points=38)], [ref_row('أ', '100', points=35)], {'100': '11'})
        self.assertFalse(out['agrees'])
        self.assertEqual(out['diff_n'], 1)

    def test_a_row_that_needed_a_name_match_is_counted_not_silent(self):
        # the crosswalk does not know this team, so the row falls back to its display name and says so
        out = call([row('أ', '11')], [ref_row('أ', '999')], {'999': '77'})
        self.assertEqual(out['compared_by'], {'id': 0, 'name': 1, 'unmatched': 0})

    def test_a_row_missing_from_the_reference_is_a_difference(self):
        out = call([row('أ', '11'), row('ب', '22')], [ref_row('أ', '100')], {'100': '11'})
        self.assertEqual(out['diff_n'], 1)
        self.assertEqual(out['compared_by']['unmatched'], 1)
        self.assertFalse(out['agrees'])

    def test_the_same_24_rows_under_two_spellings_now_agree(self):
        # the shape of the real c365:1 table: same clubs, every name spelled differently, one id per team
        mine = [row('بريستول سيتي', '11'), row('كوينز بارك رينجرز', '22')]
        ref = [ref_row('بريستول', '100'), ref_row('كيو بي آر', '200')]
        out = call(mine, ref, {'100': '11', '200': '22'})
        self.assertEqual(out['compared_by'], {'id': 2, 'name': 0, 'unmatched': 0})
        self.assertEqual(out['diff_n'], 0)


if __name__ == '__main__':
    unittest.main()
