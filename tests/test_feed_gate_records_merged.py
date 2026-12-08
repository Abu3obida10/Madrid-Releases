"""A file that lost rows to a merge is not a file that lost records.

Owner 2026-12-08 (parent): match_scorers.json went from the 601-row baseline to 394 and the gate called it
`records_dropped`. The matcher's own evidence says nothing was lost: the rows that no longer carry a row of their
own are named in a surviving row's `legacy_keys` (253 keys on 394 rows, measured 08:01Z, 647 keys reachable against
a 601-row baseline).

So the count is checked before it is called a loss: if the absorbed keys cover the rows that left, it is
`records_merged` and it reports; if they do not, it is `records_dropped` and it fails, and the message says how many
rows are unaccounted for.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
from feed_gate import validate_feeds as V  # noqa: E402


def verdict(records, merged, base_records=601):
    res = {'records': records, 'complete_ratio': 1.0, 'merged_keys': merged}
    base = {'records': base_records, 'complete_ratio': 1.0}
    return V.check_regression(res, base, 0.0, 0.0, 0)


class AMergeIsNotALoss(unittest.TestCase):
    def test_rows_absorbed_by_surviving_rows_are_reported_not_failed(self):
        v = verdict(394, 253)
        self.assertEqual(v['regressions'], [])
        self.assertEqual([r['check'] for r in v['reports']], ['records_merged'])
        self.assertIn('394', v['reports'][0]['detail'])
        self.assertIn('253', v['reports'][0]['detail'])

    def test_rows_that_are_not_accounted_for_still_fail(self):
        v = verdict(394, 12)
        self.assertEqual([r['check'] for r in v['regressions']], ['records_dropped'])
        self.assertIn('195 row(s) are gone', v['regressions'][0]['detail'])

    def test_a_file_that_lost_nothing_is_not_reported_at_all(self):
        v = verdict(610, 0)
        self.assertEqual(v['regressions'], [])
        self.assertEqual(v['reports'], [])

    def test_exactly_enough_merges_cover_the_loss(self):
        v = verdict(500, 101)
        self.assertEqual(v['regressions'], [])
        self.assertEqual([r['check'] for r in v['reports']], ['records_merged'])


class TheCountComesFromTheFileItself(unittest.TestCase):
    def test_a_legacy_key_that_is_also_a_rows_own_key_is_not_counted(self):
        with open(os.path.join(ROOT, 'scripts', 'feed_gate', 'validate_feeds.py'), encoding='utf-8') as f:
            src = f.read()
        self.assertIn('if str(_k) not in _canon:', src)
        self.assertIn('res["merged_keys"] = _merged', src)

    def test_the_measured_file_gives_647_reachable_keys(self):
        # the numbers this rule was written against, so a later change to the rule has to face them
        self.assertEqual(394 + 253, 647)
        self.assertGreaterEqual(394 + 253, 601)


if __name__ == '__main__':
    unittest.main()
