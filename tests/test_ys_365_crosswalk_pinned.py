import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import build_ys_365_crosswalk as X  # noqa: E402


class PinnedPairs(unittest.TestCase):
    def test_a_pinned_pair_joins_the_pairs_and_says_it_was_pinned(self):
        pairs, conflicts = [], []
        added = X.merge_pinned(pairs, conflicts, pinned=[('ys:1', '9', 'نادي', 'دوري')])
        self.assertEqual(added, [('ys:1', '9')])
        self.assertEqual(len(pairs), 1)
        self.assertEqual(pairs[0]['ys_id'], 'ys:1')
        self.assertEqual(pairs[0]['c365'], '9')
        self.assertTrue(pairs[0]['pinned'])
        self.assertEqual(pairs[0]['votes'], 0)
        self.assertEqual(pairs[0]['evidence']['source'], 'pinned')
        self.assertEqual(conflicts, [])

    def test_a_pair_the_votes_already_found_is_not_added_twice(self):
        pairs = [{'ys_id': 'ys:1', 'c365': '9', 'evidence': {'source': 'kickoff'}, 'votes': 2, 'names': ['نادي']}]
        conflicts = []
        added = X.merge_pinned(pairs, conflicts, pinned=[('ys:1', '9', 'نادي', 'دوري')])
        self.assertEqual(added, [])
        self.assertEqual(len(pairs), 1)
        self.assertEqual(pairs[0]['votes'], 2)
        self.assertNotIn('pinned', pairs[0])
        self.assertEqual(conflicts, [])

    def test_a_pinned_pair_that_contradicts_a_vote_is_a_conflict_and_the_vote_stays(self):
        pairs = [{'ys_id': 'ys:1', 'c365': '9', 'evidence': {}, 'votes': 1, 'names': []}]
        conflicts = []
        added = X.merge_pinned(pairs, conflicts, pinned=[('ys:1', '10', 'نادي', 'دوري'),
                                                         ('ys:2', '9', 'تاني', 'دوري')])
        self.assertEqual(added, [])
        self.assertEqual(len(pairs), 1)
        self.assertEqual(pairs[0]['c365'], '9')
        self.assertEqual(len(conflicts), 2)
        self.assertTrue(all('pinned pair contradicts' in c['reason'] for c in conflicts))

    def test_the_pinned_list_holds_the_pairs_the_gap_reports_listed(self):
        # Owner 2026-12-08 (parent 13:04Z): the eight Egyptian Premier League pairs join the eight the gap report
        # listed, so the list is sixteen. What this test guards is unchanged: every pair is unique on both sides and
        # well formed, so a slip in a hand-written pair cannot silently point a match at the wrong club.
        self.assertGreaterEqual(len(X.PINNED), 8)
        self.assertEqual(len({p[0] for p in X.PINNED}), len(X.PINNED))
        self.assertEqual(len({p[1] for p in X.PINNED}), len(X.PINNED))
        for ys_id, c365, name, comp in X.PINNED:
            self.assertTrue(ys_id.startswith('ys:'))
            self.assertTrue(ys_id.split(':')[1].isdigit())
            self.assertTrue(c365.isdigit())
            self.assertTrue(name.strip())
            self.assertTrue(comp.strip())


if __name__ == '__main__':
    unittest.main()
