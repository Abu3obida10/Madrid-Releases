"""The crosswalk carries its file forward, and drops a pair this run reads differently.

Measured 2026-12-16: `ys_365_crosswalk.json` stood at 393 pairs built on 2026-12-10T23:20Z and nothing in the
repository rebuilt it. The build starts from scratch - `main()` never reads its own output - so the only affordable
cadence (`--days 1`, two fetches instead of fifty-three) would have replaced all 393 pairs with what one day of
fixtures proves. The fix is a merge that carries the file forward; the condition on it is the condition the votes
are already held to, one ys id never maps to two competitors, and a pair this run contradicts is dropped rather
than kept because it was there first.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'scripts'))

import build_ys_365_crosswalk as B


def pair(ys_id, c365, votes=1, **kw):
    p = {'ys_id': ys_id, 'c365': c365,
         'evidence': {'match_key': '2026-12-10|19:45|%s|ys:1' % ys_id, 'kickoff_utc': '2026-12-10T19:45:00Z'},
         'votes': votes, 'names': ['اسم']}
    p.update(kw)
    return p


class T(unittest.TestCase):
    def test_the_flag_exists_and_is_off_by_default(self):
        ap = B.build_parser()
        self.assertFalse(ap.parse_args([]).merge_existing)
        self.assertTrue(ap.parse_args(['--merge-existing']).merge_existing)

    def test_a_carried_pair_stays_when_nothing_contradicts_it(self):
        pairs = [pair('ys:2', '200')]                     # this run proved one pair
        conflicts = []
        carried, dropped = B.merge_existing(pairs, conflicts, [pair('ys:1', '100', votes=3)])
        self.assertEqual((carried, dropped), (1, 0))
        self.assertEqual({(p['ys_id'], p['c365']) for p in pairs}, {('ys:1', '100'), ('ys:2', '200')})
        self.assertEqual(conflicts, [])

    def test_a_carried_pair_keeps_its_evidence_and_says_when_it_was_last_backed(self):
        pairs, conflicts = [], []
        B.merge_existing(pairs, conflicts, [pair('ys:1', '100', votes=3)],
                         carried_at='2026-12-16T12:00:00Z', carried_from='2026-12-10T23:20:26Z')
        p = pairs[0]
        self.assertEqual(p['votes'], 3, 'the number of reads that backed it travels with it')
        self.assertEqual(p['last_seen_utc'], '2026-12-10T19:45:00Z',
                         'the newest moment its own evidence names, not the moment it was carried')
        self.assertEqual(p['carried_at'], '2026-12-16T12:00:00Z')
        self.assertEqual(p['carried_from'], '2026-12-10T23:20:26Z')
        self.assertEqual(p['evidence']['match_key'], '2026-12-10|19:45|ys:1|ys:1')

    def test_a_pair_this_run_contradicts_is_dropped_and_named(self):
        pairs = [pair('ys:1', '200')]                     # this run reads ys:1 as 200
        conflicts = []
        carried, dropped = B.merge_existing(pairs, conflicts, [pair('ys:1', '100')])
        self.assertEqual((carried, dropped), (0, 1), 'the read wins: the carried pair does not stay')
        self.assertEqual([(p['ys_id'], p['c365']) for p in pairs], [('ys:1', '200')])
        self.assertEqual(len(conflicts), 1)
        self.assertIn('ys:1', conflicts[0]['reason'])
        self.assertIn('100', conflicts[0]['reason'])
        self.assertIn('200', conflicts[0]['reason'])

    def test_a_competitor_this_run_contradicts_is_dropped_too(self):
        pairs = [pair('ys:9', '100')]                     # this run maps competitor 100 to ys:9
        conflicts = []
        carried, dropped = B.merge_existing(pairs, conflicts, [pair('ys:1', '100')])
        self.assertEqual((carried, dropped), (0, 1))
        self.assertEqual(len(conflicts), 1, 'one competitor cannot carry two ys ids')

    def test_a_pair_proven_again_is_not_duplicated(self):
        pairs = [pair('ys:1', '100')]
        carried, dropped = B.merge_existing(pairs, [], [pair('ys:1', '100', votes=9)])
        self.assertEqual((carried, dropped), (0, 0))
        self.assertEqual(len(pairs), 1, 'the vote entry already carries the better evidence')

    def test_a_pinned_pair_is_carried_as_pinned_and_still_loses_to_a_read(self):
        pairs, conflicts = [], []
        B.merge_existing(pairs, conflicts, [pair('ys:7', '700', pinned=True, votes=0)])
        self.assertTrue(pairs[0].get('pinned'))
        pairs = [pair('ys:7', '701')]
        conflicts = []
        carried, dropped = B.merge_existing(pairs, conflicts, [pair('ys:7', '700', pinned=True, votes=0)])
        self.assertEqual((carried, dropped), (0, 1), 'even a hand-checked pair goes when a read contradicts it')

    def test_a_rejection_is_carried_so_a_miss_stays_auditable(self):
        """The first incremental run would have cut 333 recorded rejections to the 15 the day offered."""
        rejected = [{'match_key': 'k1', 'side': 'home', 'ys_id': 'ys:1', 'reason': 'two candidates'}]
        existing = [{'match_key': 'k1', 'side': 'home', 'ys_id': 'ys:1', 'reason': 'older wording'},
                    {'match_key': 'k2', 'side': 'away', 'ys_id': 'ys:2', 'reason': 'no competitor at this kickoff'}]
        carried = B.merge_rejected(rejected, existing, carried_at='2026-12-16T12:00:00Z')
        self.assertEqual(carried, 1, 'the one this run re-offered is not duplicated')
        self.assertEqual(len(rejected), 2)
        self.assertEqual(rejected[0]['reason'], 'two candidates', 'this run own refusal stands')
        self.assertEqual(rejected[1]['carried_at'], '2026-12-16T12:00:00Z')
        self.assertEqual(rejected[1]['reason'], 'no competitor at this kickoff')

    def test_no_file_carries_nothing(self):
        self.assertEqual(B.load_existing('/nonexistent/ys_365_crosswalk.json'), ([], [], None))

    def test_a_file_that_cannot_be_parsed_carries_nothing(self):
        import tempfile
        with tempfile.NamedTemporaryFile('w', suffix='.json', delete=False) as f:
            f.write('{not json')
            path = f.name
        try:
            self.assertEqual(B.load_existing(path), ([], [], None))
        finally:
            os.unlink(path)

    def test_the_file_it_reads_is_its_own_output(self):
        import tempfile, json as _json
        with tempfile.NamedTemporaryFile('w', suffix='.json', delete=False) as f:
            _json.dump({'generated_at': '2026-12-10T23:20:26Z', 'pairs': [pair('ys:1', '100')],
                        'rejected': [{'match_key': 'k1', 'side': 'home', 'ys_id': 'ys:9', 'reason': 'two candidates'}]}, f)
            path = f.name
        try:
            pairs, rejected, stamp = B.load_existing(path)
            self.assertEqual(len(pairs), 1)
            self.assertEqual(stamp, '2026-12-10T23:20:26Z', 'the build it was carried out of is named')
            self.assertEqual(len(rejected), 1, 'the rejections travel with the pairs')
        finally:
            os.unlink(path)


if __name__ == '__main__':
    unittest.main()
