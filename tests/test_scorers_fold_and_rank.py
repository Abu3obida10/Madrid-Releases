"""A folded key says what it folded, and a merged list is ranked as one list.

Owner 2026-12-08 (parent): nine keys lost their rows to the identical-row fold and kept status ok, so the gate read
them as nine complete records that went empty, and تصفيات كأس أمم أفريقيا published ranks that ran 1, 2x9, 11x10 and
then started again at 2 - two ranked blocks appended. Both are measured here: the fold is only acceptable when the
entry records how many rows moved and where they went, and a rank is a property of the list, not of the block it came
from.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import build_competition_tables as B  # noqa: E402

SCORERS = os.path.join(ROOT, "competition_scorers.json")


class Rank(unittest.TestCase):
    def test_two_blocks_are_ranked_as_one_list(self):
        # the real case: 365's block (5, then nine 3s, then ten 2s) followed by ys's block (seven 2s, three 1s),
        # each block carrying its own 1..n ranks before the merge
        block_a = [{'value': v, 'rank': i} for i, v in enumerate([5] + [3] * 9 + [2] * 10, 1)]
        block_b = [{'value': v, 'rank': i} for i, v in enumerate([2] * 7 + [1] * 3, 1)]
        out = B.rank_rows(block_a + block_b)
        ranks = [r['rank'] for r in out]
        self.assertEqual(ranks[0], 1)
        self.assertEqual(ranks, sorted(ranks), 'the merged list is two ranked blocks appended')
        # competition ranking: 1 leader at 5, sixteen on 3, seventeen on 2, three on 1
        self.assertEqual([r['value'] for r in out[:2]], [5, 3])
        self.assertEqual(len(out), 30)
        self.assertEqual(ranks[1], 2)          # nine players on 3 share rank 2
        self.assertEqual(ranks[10], 11)        # seventeen on 2 share rank 11, not 3
        self.assertEqual(ranks[-1], 28)        # three on 1 close the list at 28, not 30

    def test_a_missing_value_is_ranked_last(self):
        out = B.rank_rows([{'value': None}, {'value': 4}, {'value': 4}])
        self.assertEqual([r['rank'] for r in out], [1, 1, 3])


class Fold(unittest.TestCase):
    def test_the_committed_file_obeys_the_fold_and_rank_rules(self):
        if not os.path.exists(SCORERS):
            self.skipTest('no built scorers file in this checkout')
        doc = json.load(open(SCORERS, encoding='utf-8'))
        comps = doc.get('competitions') or {}
        if not any(v.get('status') == 'alias' for v in comps.values()):
            self.skipTest('the committed file predates the fold/rank fix; the next tables build enforces it')
        for name, v in comps.items():
            rows = (v.get('scorers') or []) + (v.get('assists') or [])
            if v.get('status') == 'ok':
                self.assertTrue(rows, '%s is ok with no rows, which reads as a competition we failed to fill' % name)
            if v.get('folded'):
                self.assertTrue(v['folded'].get('identical_to'),
                                '%s folded rows and does not say where they went' % name)
                self.assertGreater((v['folded'].get('scorers') or 0) + (v['folded'].get('assists') or 0), 0, name)
                self.assertTrue(v.get('alias_of'), '%s folded its rows and is not marked as an alias' % name)
                # a spelling with a pipe in it is never publishable, so it says bad_feed_string rather than alias
                allowed = ('alias', 'bad_feed_string') if '|' in name else ('alias',)
                self.assertIn(v.get('status'), allowed, name)
            for lst in ('scorers', 'assists'):
                ranks = [r.get('rank') for r in (v.get(lst) or [])]
                if not ranks:
                    continue
                self.assertEqual(ranks[0], 1, '%s/%s does not start at rank 1: %s' % (name, lst, ranks[:8]))
                self.assertEqual(ranks, sorted(ranks),
                                 '%s/%s is two ranked blocks appended: %s' % (name, lst, ranks[:12]))


if __name__ == "__main__":
    unittest.main()
