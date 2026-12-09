"""A chalked-off goal that was published and is gone is a loss, and this is the check that says so by name.

On 2026-12-08 the collapse to one row per fixture took 19 chalked-off goals out of match_scorers.json over
17 matches and this lane stayed green, because every count it looked at counted goals and a goal that was chalked off
is not one. These tests pin the three answers the guard has to get right: a drop on a match that is still published
is red, a match that left the file is not this guard's business, and a goal that counts is never mistaken for one
that was chalked off.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import publish_integrity as P  # noqa: E402


def entry(name, minute, type_=None, side='home'):
    e = {'player_name_ar': name, 'side': side, 'minute': minute}
    if type_:
        e['type'] = type_
    return e


def doc(*rows):
    return {'rows': list(rows)}


def row(key, scorers):
    return {'match_key': key, 'scorers': scorers}


class Counts(unittest.TestCase):
    def test_only_the_chalked_off_entries_are_counted(self):
        d = doc(row('k1', [entry('أ', 10), entry('ب', 20, 'disallowed'), entry('ج', 30, 'penalty'),
                           entry('د', 40, 'own'), entry('ه', 50, 'disallowed')]))
        self.assertEqual(P.chalked_off_counts(d), {'k1': 2})

    def test_a_row_with_no_chalked_off_goal_is_recorded_as_zero(self):
        # the zero is the point: a match whose chalked-off goals all vanished must not read as a missing key
        d = doc(row('k1', [entry('أ', 10)]))
        self.assertEqual(P.chalked_off_counts(d), {'k1': 0})

    def test_a_row_with_no_list_is_zero(self):
        self.assertEqual(P.chalked_off_counts(doc({'match_key': 'k1'})), {'k1': 0})


class Drops(unittest.TestCase):
    def test_a_published_chalked_off_goal_that_is_gone_is_a_drop(self):
        self.assertEqual(P.chalked_off_entries_dropped({'k1': 2}, {'k1': 0}), [('k1', 2, 0)])
        self.assertEqual(P.chalked_off_entries_dropped({'k1': 2}, {'k1': 1}), [('k1', 2, 1)])

    def test_the_same_count_is_not_a_drop(self):
        self.assertEqual(P.chalked_off_entries_dropped({'k1': 2}, {'k1': 2}), [])

    def test_more_than_before_is_not_a_drop(self):
        self.assertEqual(P.chalked_off_entries_dropped({'k1': 1}, {'k1': 3}), [])

    def test_a_match_that_left_the_file_is_not_a_drop(self):
        # ageing out of the centre is not a loss of a chalked-off goal; unserved_finished is the check for a match
        # the centre still carries
        self.assertEqual(P.chalked_off_entries_dropped({'k1': 2}, {}), [])

    def test_a_new_match_is_not_a_drop(self):
        self.assertEqual(P.chalked_off_entries_dropped({}, {'k2': 1}), [])

    def test_every_dropped_match_is_named(self):
        before = {'2026-12-03|15:00|ys:1|ys:2': 2, '2026-12-03|20:00|ys:3|ys:4': 2, 'k3': 1}
        after = {'2026-12-03|15:00|ys:1|ys:2': 0, '2026-12-03|20:00|ys:3|ys:4': 0, 'k3': 1}
        self.assertEqual(P.chalked_off_entries_dropped(before, after),
                         [('2026-12-03|15:00|ys:1|ys:2', 2, 0), ('2026-12-03|20:00|ys:3|ys:4', 2, 0)])

    def test_a_row_held_for_review_is_not_a_silent_loss(self):
        # the file records the decision on the row (needs_review, incomplete, not_parsed); a guard that fired on it
        # would fire on routine holding
        before = {'k1': 2, 'k2': 1}
        after = {'k1': 0, 'k2': 0}
        d = doc({'match_key': 'k1', 'scorers': [], 'scorers_state': 'needs_review'},
                {'match_key': 'k2', 'scorers': [], 'scorers_state': 'incomplete'},
                {'match_key': 'k3', 'scorers': [], 'scorers_state': 'parsed'})
        self.assertEqual(P.held_keys(d), {'k1', 'k2'})
        self.assertEqual(P.chalked_off_entries_dropped(before, after, P.held_keys(d)), [])

    def test_a_parsed_row_that_lost_them_is_still_a_loss(self):
        # every one of the 17 matches of 2026-12-08 was parsed with a list when it lost its chalked-off goals
        d = doc({'match_key': 'k1', 'scorers': [], 'scorers_state': 'parsed'})
        self.assertEqual(P.chalked_off_entries_dropped({'k1': 2}, {'k1': 0}, P.held_keys(d)), [('k1', 2, 0)])


class AcrossAReKey(unittest.TestCase):
    """The 2026-12-08 loss moved the keys and the goals in the same commit, so the guard has to read the centre."""

    CENTRE = {'matches': [
        {'match_key': '2026-12-03|15:00|ys:139526|ys:101757',
         'legacy_keys': ['2026-12-03|15:00|petrol-asyut|el-mokawloon-sc']},
        {'match_key': '2026-12-03|20:00|ys:8586|ys:9879',
         'legacy_keys': ['2026-12-03|20:00|tottenham-hotspur|fulham-fc']},
    ]}

    def test_the_centre_supplies_one_key_for_both_forms(self):
        idx = P.centre_key_index(self.CENTRE)
        self.assertEqual(idx['2026-12-03|15:00|petrol-asyut|el-mokawloon-sc'],
                         '2026-12-03|15:00|ys:139526|ys:101757')

    def test_a_drop_is_seen_across_a_re_key(self):
        idx = P.centre_key_index(self.CENTRE)
        was = P.chalked_off_counts(doc(
            row('2026-12-03|15:00|petrol-asyut|el-mokawloon-sc',
                [entry('حسن شاكوش', 22, 'disallowed'), entry('محمد سالم', 63, 'disallowed')]),
            row('2026-12-03|20:00|tottenham-hotspur|fulham-fc',
                [entry('بيدرو بورو', 30, 'disallowed')])), idx)
        now = P.chalked_off_counts(doc(
            row('2026-12-03|15:00|ys:139526|ys:101757', [entry('محمد سالم', 40)]),
            row('2026-12-03|20:00|ys:8586|ys:9879', [entry('لوكاس بيرغفال', 60)])), idx)
        self.assertEqual(P.chalked_off_entries_dropped(was, now),
                         [('2026-12-03|15:00|ys:139526|ys:101757', 2, 0),
                          ('2026-12-03|20:00|ys:8586|ys:9879', 1, 0)])

    def test_without_the_centre_the_two_forms_are_two_matches(self):
        # this is why the index is not optional: compared by raw key the drop above is invisible
        was = {'2026-12-03|15:00|petrol-asyut|el-mokawloon-sc': 2}
        now = {'2026-12-03|15:00|ys:139526|ys:101757': 0}
        self.assertEqual(P.chalked_off_entries_dropped(was, now), [])


class TheServedFileToday(unittest.TestCase):
    """The guard reads the served file, so the file itself has to survive its own check."""

    def test_the_published_file_keeps_its_chalked_off_goals(self):
        path = os.path.join(ROOT, 'match_scorers.json')
        counts = P.chalked_off_counts(json.load(open(path, encoding='utf-8')))
        self.assertGreaterEqual(sum(counts.values()), 39, 'the 39 chalked-off goals measured on 2026-12-09')
        # and the guard, run against itself, finds nothing
        self.assertEqual(P.chalked_off_entries_dropped(counts, counts), [])


if __name__ == '__main__':
    unittest.main()
