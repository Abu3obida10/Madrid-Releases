"""The rule: a corrected kick-off is a correction, a different date is a different fixture.

Written after four fixtures were published twice on 2026-12-06, and one repair then ate two real fixtures
(Al Ahly 15/01 and Man Utd 07/01) by treating a home leg and an away leg as duplicates.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import merge_same_identity as M


def row(key, kickoff, pairs=1, broadcasts=1, canon='c|ys:1|ys:2', source=None):
    m = {'match_key': key, 'kickoff_utc': kickoff, 'date': kickoff[:10] if kickoff else '',
         'pairs': [{}] * pairs, 'broadcasts': [{}] * broadcasts, 'canon': canon}
    if source:
        m['kickoff_source'] = source
    return m


class SameFixtureTest(unittest.TestCase):
    def test_same_day_is_one_fixture(self):
        self.assertTrue(M.same_fixture(row('k', '2026-12-05T15:00:00Z'), row('k2', '2026-12-05T16:35:00Z')))

    def test_different_day_is_two_fixtures(self):
        self.assertFalse(M.same_fixture(row('k', '2026-12-05T15:00:00Z'), row('k2', '2026-12-08T15:00:00Z')))

    def test_missing_day_never_merges(self):
        self.assertFalse(M.same_fixture(row('k', None), row('k2', None)))

    def test_same_day_two_times_merges_into_one_row(self):
        kept, merged, _ = M.plan([row('a', '2026-12-05T15:00:00Z'), row('b', '2026-12-05T16:35:00Z')])
        self.assertEqual(merged, 1)
        self.assertEqual(len(kept), 1)
        self.assertEqual(len(kept[0]['merged_duplicates']), 1)

    def test_two_legs_stay_two_rows(self):
        kept, merged, _ = M.plan([row('a', '2027-01-15T18:00:00Z'), row('b', '2027-01-07T18:00:00Z')])
        self.assertEqual(merged, 0)
        self.assertEqual(len(kept), 2)

    def test_correction_wins_over_the_richer_row(self):
        kept, merged, _ = M.plan([row('feed', '2026-12-05T16:35:00Z', pairs=3, broadcasts=3),
                                  row('fixed', '2026-12-05T15:00:00Z', source='kickoff_map')])
        self.assertEqual(merged, 1)
        self.assertEqual(kept[0]['kickoff_utc'], '2026-12-05T15:00:00Z')

    def test_rows_without_a_canon_pair_are_left_alone(self):
        kept, merged, _ = M.plan([row('a', '2026-12-05T15:00:00Z', canon=''),
                                  row('b', '2026-12-05T16:35:00Z', canon='')])
        self.assertEqual(merged, 0)
        self.assertEqual(len(kept), 2)


if __name__ == '__main__':
    unittest.main()
