"""A ratio that fell because the file grew is reported; a count that fell still fails.

Owner 2026-12-07 (parent): competition_scorers went from 36 entries at 75.0% complete to 51 at 52.9% with the
complete count unchanged at 27 - 15 new entries, 14 of them no_source and one marker - and the gate called it a
regression. The fix is a dilution path, and the second case here is what keeps it a fix rather than a loosening:
one entry going ok -> no_source must still fail.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts', 'feed_gate'))
import validate_feeds as V  # noqa: E402


def verdict(records, complete, base_records=36, base_complete=0.75):
    res = {'records': records, 'complete_ratio': complete / float(records)}
    base = {'records': base_records, 'complete_ratio': base_complete}
    return V.check_regression(res, base, 0.05, 0.05, 2)


def checks(v, key):
    return [r['check'] for r in v[key]]


class CompleteRatio(unittest.TestCase):
    def test_a_bigger_file_with_the_same_complete_count_is_dilution(self):
        v = verdict(51, 27)
        self.assertEqual(checks(v, 'regressions'), [])
        self.assertEqual(checks(v, 'reports'), ['complete_ratio_diluted'])

    def test_a_complete_count_that_fell_still_fails(self):
        v = verdict(51, 26)
        self.assertIn('complete_ratio_dropped', checks(v, 'regressions'))

    def test_a_file_that_did_not_grow_and_lost_nothing_is_silent(self):
        v = verdict(36, 27)
        self.assertEqual(v['regressions'], [])
        self.assertEqual(v['reports'], [])


if __name__ == '__main__':
    unittest.main()
