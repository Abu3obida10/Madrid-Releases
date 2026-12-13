"""A conflict a cycle does not re-derive survives the merge, and so does an unverified reading.

Owner 2026-12-13 (parent): "stats_conflicts الممسوح بالـmerge". The merge module already carries `stats_conflicts`
(the 2026-12-10 loss of 36 rows and 55 fields is what `carry` was written for), and the stats builder passes it.
`stats_unverified` is the same kind of record - a reading the row keeps until a fresh read settles it - and it was
left out of the carry list, so the next rebuild dropped it.

Measured on the served match_stats.json at 16:48Z: 417 rows, 13 carrying `stats_conflicts` and 5 carrying
`stats_unverified`.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import lineup_index_merge as m  # noqa: E402

CARRY = ('stats_conflicts', 'stats_unverified')


class ARecordTheCycleDoesNotRederive(unittest.TestCase):
    def disk(self):
        return [{'match_key': 'k', 'stats_conflicts': [{'key': 'shots', 'home': 26, 'away': 6}],
                 'stats_unverified': [{'key': 'possession', 'status': 'single-source'}]}]

    def test_a_rebuilt_row_that_says_nothing_about_the_conflict_keeps_it(self):
        run = [{'match_key': 'k', 'stats': {'shots': {'home': 1, 'away': 0}}}]
        out = m.merge_rows(self.disk(), self.disk(), run, carry=CARRY)
        self.assertEqual([{'key': 'shots', 'home': 26, 'away': 6}], out[0]['stats_conflicts'])

    def test_a_rebuilt_row_that_says_nothing_about_the_unverified_reading_keeps_it(self):
        run = [{'match_key': 'k', 'stats': {'possession': {'home': 1, 'away': 0}}}]
        out = m.merge_rows(self.disk(), self.disk(), run, carry=CARRY)
        self.assertEqual([{'key': 'possession', 'status': 'single-source'}], out[0]['stats_unverified'])

    def test_an_explicit_empty_list_clears_it(self):
        # "this cycle asked and settled it" is a value, and it must win over the carried record
        run = [{'match_key': 'k', 'stats_conflicts': [], 'stats_unverified': []}]
        out = m.merge_rows(self.disk(), self.disk(), run, carry=CARRY)
        self.assertEqual([], out[0]['stats_conflicts'])
        self.assertEqual([], out[0]['stats_unverified'])

    def test_the_stats_builder_carries_both_records(self):
        # the module can carry a field and the builder can still not ask for it: that is how stats_unverified was
        # being dropped while stats_conflicts survived, with the carry mechanism working the whole time.
        with open(os.path.join(ROOT, 'scripts', 'build_match_stats.py'), encoding='utf-8') as fh:
            src = fh.read()
        self.assertIn("carry=('stats_conflicts', 'stats_unverified')", src)

    def test_without_the_carry_the_record_is_lost_which_is_the_defect(self):
        run = [{'match_key': 'k', 'stats': {'shots': {'home': 1, 'away': 0}}}]
        out = m.merge_rows(self.disk(), self.disk(), run, carry=('stats_conflicts',))
        self.assertIn('stats_conflicts', out[0])
        self.assertNotIn('stats_unverified', out[0])


if __name__ == '__main__':
    unittest.main()
