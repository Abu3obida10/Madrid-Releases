"""A fix the resolver proved reaches the h2h queue.

Owner 2026-12-09 (parent 11:51): build_match_h2h read data/fotmob_match_ids.json only, which stood at its 2026-12-07
stamp, while the resolver writes data/fotmob_id_fixes.json. 217 proved ids reached match_stats and the details
feed and never h2h.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

import build_match_h2h as h  # noqa: E402

MK = '2026-12-20|16:00|ys:101745|ys:102049'
ROW = {'match_key': MK, 'home_team_id': 101745, 'away_team_id': 102049}


def ids_with(fixes, id_map=None, stats=None):
    def fake_load(name, default=None):
        if name == 'data/fotmob_match_ids.json':
            return {'ids': id_map or {}}
        if name == 'data/fotmob_id_fixes.json':
            return {'matches': fixes}
        if name == 'match_stats.json':
            return {'matches': stats or []}
        return default if default is not None else {}
    real = h.load
    h.load = fake_load
    try:
        return h.fotmob_ids([ROW])
    finally:
        h.load = real


class ResolverFixes(unittest.TestCase):
    def test_a_found_and_verified_fix_reaches_the_queue(self):
        ids = ids_with({MK: {'status': 'found', 'verified': True, 'new_id': 5996001}})
        self.assertEqual(ids.get(MK), '5996001')

    def test_an_unverified_or_not_found_fix_does_not(self):
        for fix in ({'status': 'found', 'verified': False, 'new_id': 5996001},
                    {'status': 'unverified', 'verified': True, 'new_id': 5996001},
                    {'status': 'not_found', 'verified': False}):
            self.assertNotIn(MK, ids_with({MK: fix}))

    def test_an_id_the_map_already_proves_is_not_replaced(self):
        ids = ids_with({MK: {'status': 'found', 'verified': True, 'new_id': 5996001}},
                       id_map={MK: {'status': 'verified', 'fotmob_id': 5990000}})
        self.assertEqual(ids.get(MK), '5990000')

    def test_a_fix_that_is_a_team_id_is_never_used(self):
        ids = ids_with({MK: {'status': 'found', 'verified': True, 'new_id': 101745}})
        self.assertNotIn(MK, ids)

    def test_a_verified_fix_outranks_a_stats_row(self):
        ids = ids_with({MK: {'status': 'found', 'verified': True, 'new_id': 5996001}},
                       stats=[{'match_key': MK, 'fotmob_match_id': 5995555}])
        self.assertEqual(ids.get(MK), '5996001')


if __name__ == '__main__':
    unittest.main()
