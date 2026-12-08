"""The cross-check matches teams by id, and it only states a verdict when the comparison can carry one.

Owner 2026-12-08 (main): competition_standings.json carried agrees false with diff_n 57 for c365:1. 10 of the 57
were rows "not in the published table" that were the same clubs under another spelling, and 47 were value
differences one round of matches apart because match_table.json was written 24 minutes earlier. A verdict built that
way is worse than no verdict: it says the data is wrong when the comparison is.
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


def call(mine, ref_rows, ys_to_365=None, ours='2026-12-08T10:03:10Z', ref='2026-12-08T10:05:00Z'):
    tables = [{'kind': 'league', 'row_count': len(mine), 'rows': mine}]
    reftable = {'league_id': '48', 'rows': ref_rows}
    return B.compare_published('الدوري', tables, {}, {'48': reftable}, {'الدوري': {'league_id': '48'}},
                               ys_to_365=ys_to_365, ours_updated_at=ours, ref_updated_at=ref)


class T(unittest.TestCase):
    def test_two_spellings_of_one_club_are_the_same_row(self):
        # our row and the reference row carry different Arabic spellings; the ids say they are one team
        out = call([row('بريستول سيتي', '11')], [ref_row('بريستول', '100')], {'100': '11'})
        self.assertEqual(out['compared_by'], {'id': 1, 'name': 0, 'unmatched': 0})
        self.assertEqual(out['diff_n'], 0)
        self.assertTrue(out['agrees'])
        self.assertEqual(out['compared_against'], 'current')

    def test_a_real_value_difference_on_a_current_reference_is_false(self):
        out = call([row('أ', '11', points=38)], [ref_row('أ', '100', points=35)], {'100': '11'})
        self.assertFalse(out['agrees'])
        self.assertEqual(out['compared_against'], 'current')
        self.assertEqual(out['diff_n'], 1)

    def test_a_reference_written_before_the_build_has_no_verdict(self):
        out = call([row('أ', '11', points=38)], [ref_row('أ', '100', points=35)], {'100': '11'},
                   ours='2026-12-08T10:03:10Z', ref='2026-12-08T09:39:36Z')
        self.assertIsNone(out['agrees'])
        self.assertEqual(out['compared_against'], 'stale')
        self.assertEqual(out['compared_reference_updated_at'], '2026-12-08T09:39:36Z')
        self.assertEqual(out['compared_ours_updated_at'], '2026-12-08T10:03:10Z')
        # the difference is still reported, it just is not called a disagreement
        self.assertEqual(out['diff_n'], 1)

    def test_a_row_that_needed_a_name_match_is_counted_and_has_no_verdict(self):
        out = call([row('أ', '11')], [ref_row('أ', '999')], {'999': '77'})
        self.assertEqual(out['compared_by'], {'id': 0, 'name': 1, 'unmatched': 0})
        self.assertIsNone(out['agrees'])
        self.assertEqual(out['compared_against'], 'not_by_id')

    def test_a_row_missing_from_the_reference_is_a_difference(self):
        out = call([row('أ', '11'), row('ب', '22')], [ref_row('أ', '100')], {'100': '11'})
        self.assertEqual(out['diff_n'], 1)
        self.assertEqual(out['compared_by']['unmatched'], 1)
        self.assertIsNone(out['agrees'])
        self.assertEqual(out['compared_against'], 'not_by_id')

    def test_an_unreadable_reference_time_is_unknown_not_a_verdict(self):
        out = call([row('أ', '11')], [ref_row('أ', '100')], {'100': '11'}, ref=None)
        self.assertIsNone(out['agrees'])
        self.assertEqual(out['compared_against'], 'unknown')

    def test_the_same_24_rows_under_two_spellings_now_agree(self):
        # the shape of the real c365:1 table: same clubs, every name spelled differently, one id per team
        mine = [row('بريستول سيتي', '11'), row('كوينز بارك رينجرز', '22')]
        ref = [ref_row('بريستول', '100'), ref_row('كيو بي آر', '200')]
        out = call(mine, ref, {'100': '11', '200': '22'})
        self.assertEqual(out['compared_by'], {'id': 2, 'name': 0, 'unmatched': 0})
        self.assertEqual(out['diff_n'], 0)
        self.assertTrue(out['agrees'])


if __name__ == '__main__':
    unittest.main()
