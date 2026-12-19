"""The cancelled-goal counter describes the file, not what this build appended.

Owner 2026-12-19 (parent 06:29 EET): counts.goals_cancelled read
{typed: 1, without_a_goal_row: 0} while one row carried 95 entries of the same event.
A zero beside a 95-entry row is a counter that lies, and the reader of a counter closes
the item on it.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'scripts'))
import build_match_center as bmc  # noqa: E402


class OneCancellationIsOneEntry(unittest.TestCase):
    def test_ninety_five_copies_of_one_event_shrink_to_one(self):
        rec = {'goals_cancelled_without_a_goal': [
            {'team': 'away', 'minute': 83, 'seen_at': '2026-12-17T21:56:53.305Z', 'reason_ar': 'Var'}
            for _ in range(95)]}
        self.assertEqual(bmc.shrink_the_cancelled_events(rec), 94)
        self.assertEqual(len(rec['goals_cancelled_without_a_goal']), 1)

    def test_two_different_events_both_stay(self):
        rec = {'goals_cancelled_without_a_goal': [
            {'team': 'away', 'minute': 83, 'seen_at': 'A'},
            {'team': 'home', 'minute': 12, 'seen_at': 'B'},
            {'team': 'away', 'minute': 83, 'seen_at': 'A'}]}
        self.assertEqual(bmc.shrink_the_cancelled_events(rec), 1)
        self.assertEqual(len(rec['goals_cancelled_without_a_goal']), 2)

    def test_a_row_with_one_entry_is_left_alone(self):
        rec = {'goals_cancelled_without_a_goal': [{'team': 'away', 'minute': 83, 'seen_at': 'A'}]}
        self.assertEqual(bmc.shrink_the_cancelled_events(rec), 0)
        self.assertEqual(len(rec['goals_cancelled_without_a_goal']), 1)

    def test_a_row_with_no_list_is_not_given_one(self):
        rec = {}
        self.assertEqual(bmc.shrink_the_cancelled_events(rec), 0)
        self.assertNotIn('goals_cancelled_without_a_goal', rec)


class TheCounterNamesTheFile(unittest.TestCase):
    def test_the_counters_carry_entries_and_distinct_events(self):
        src = open(os.path.join(os.path.dirname(__file__), '..', 'scripts', 'build_match_center.py'),
                   encoding='utf-8').read()
        for key in ("_gc['entries']", "_gc['distinct_events']", "_gc['rows_with_the_field']"):
            self.assertIn(key, src)
        self.assertIn("SHRUNK_CANCELLED = {'entries': 0, 'rows': 0}", src)


if __name__ == '__main__':
    unittest.main()
