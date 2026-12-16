"""One row that could not be read does not stand the whole file still.

2026-12-10: the served file stood frozen for 5.9 hours because the guard refused a build that lost a single row -
one fixture whose page came back `read_error`. A guard that protects the file from getting thinner is right; a file
that publishes nothing for six hours because one page would not open is the bigger harm, and it is the same shape
the centre already answers with a quarantine: hold the row on its own, inside a budget, and say so.

So a fixture this cycle could not read keeps the XI the published file already carries. The row says three things a
consumer needs and none of them is a guess:

  * `carried_from`    the published document the XI came from;
  * `carried_read_at` when that XI was actually read (not when this cycle looked);
  * `carry_cause`     why this cycle has no read of its own.

`checked_at` is deliberately NOT rewritten: this cycle did not read the page, and a row that says it did is the
defect `checked_at` exists to prevent.

The budget is two rows and six hours, the centre quarantine's numbers. Past either the row is left as this cycle
built it and the guard refuses the build the way it did before, so a source that is wrong everywhere still stops
the lane.
"""
import os
import sys
import unittest
import datetime as dt

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_expected_lineups as B  # noqa: E402

NOW = dt.datetime(2026, 12, 10, 5, 1, 2, tzinfo=dt.timezone.utc)


def a_side(n=11, source='365scores'):
    return {'starters': [{'name_latin': 'p%d' % i} for i in range(n)],
            'bench': [], 'source': source, 'status': 'predicted'}


def prev_row(key='k', read_at='2026-12-10T04:50:00Z', sides=('home', 'away')):
    row = {'match_key': key, 'kickoff_utc': '2026-12-10T14:45:00Z', 'checked_at': read_at,
           'state': 'both', 'home': None, 'away': None}
    for s in sides:
        row[s] = a_side()
    return row


def built_row(key='k', state='read_error'):
    return {'match_key': key, 'kickoff_utc': '2026-12-10T14:45:00Z', 'state': state,
            'checked_at': None, 'home': None, 'away': None}


PREV_DOC = {'generated_at': '2026-12-10T04:51:00Z'}


class CarryALostRow(unittest.TestCase):

    def setUp(self):
        self._carry = dict(B.CARRY)
        # eight fixtures in the build, so the 25% share cap allows two rows - the same two the old absolute cap did
        B.CARRY.update({'rows': [], 'fixtures': 8, 'eligible': 0, 'refused_share': 0, 'refused_age': 0})

    def tearDown(self):
        B.CARRY.clear()
        B.CARRY.update(self._carry)

    def test_a_row_this_cycle_could_not_read_keeps_the_published_xi(self):
        base = built_row()
        carried = B.carry_from_prev(base, prev_row(), PREV_DOC, NOW)
        self.assertEqual(carried, 2)
        self.assertEqual(len(base['home']['starters']), 11)
        self.assertEqual(base['state'], 'both')

    def test_the_carried_row_says_where_the_xi_came_from_and_when_it_was_read(self):
        base = built_row()
        B.carry_from_prev(base, prev_row(), PREV_DOC, NOW)
        self.assertEqual(base['carried_from'], '2026-12-10T04:51:00Z')
        self.assertEqual(base['carried_read_at'], '2026-12-10T04:50:00Z')
        self.assertEqual(base['carry_cause'], 'read_error')

    def test_the_row_does_not_claim_this_cycle_read_it(self):
        base = built_row()
        B.carry_from_prev(base, prev_row(), PREV_DOC, NOW)
        self.assertIsNone(base['checked_at'])

    def test_one_side_carried_leaves_the_row_one_side(self):
        base = built_row()
        B.carry_from_prev(base, prev_row(sides=('home',)), PREV_DOC, NOW)
        self.assertEqual(base['state'], 'one_side')
        self.assertIsNone(base['away'])

    def test_the_third_row_in_one_build_is_not_carried(self):
        for i in range(2):
            B.carry_from_prev(built_row('k%d' % i), prev_row('k%d' % i), PREV_DOC, NOW)
        base = built_row('k9')
        carried = B.carry_from_prev(base, prev_row('k9'), PREV_DOC, NOW)
        self.assertEqual(carried, 0)
        self.assertIsNone(base['home'])
        self.assertEqual(base['state'], 'read_error')

    def test_a_row_read_more_than_six_hours_ago_is_not_carried(self):
        base = built_row()
        carried = B.carry_from_prev(base, prev_row(read_at='2026-12-09T22:00:00Z'), PREV_DOC, NOW)
        self.assertEqual(carried, 0)
        self.assertIsNone(base['home'])

    def test_a_row_with_no_read_time_is_not_carried(self):
        base = built_row()
        self.assertEqual(B.carry_from_prev(base, prev_row(read_at=None), PREV_DOC, NOW), 0)

    def test_a_row_that_has_its_own_xi_is_left_alone(self):
        base = built_row()
        base['home'], base['away'], base['state'] = a_side(), a_side(), 'both'
        before = dict(base)
        self.assertEqual(B.carry_from_prev(base, prev_row(), PREV_DOC, NOW), 0)
        self.assertEqual(base, before)

    def test_a_published_row_with_no_xi_has_nothing_to_carry(self):
        base = built_row()
        prev = {'match_key': 'k', 'checked_at': '2026-12-10T04:50:00Z', 'home': {'starters': []},
                'away': {'starters': []}}
        self.assertEqual(B.carry_from_prev(base, prev, PREV_DOC, NOW), 0)

    def test_a_row_the_build_never_had_before_is_not_carried(self):
        base = built_row()
        self.assertEqual(B.carry_from_prev(base, {}, PREV_DOC, NOW), 0)


class TheBudgetIsAShareOfTheFile(unittest.TestCase):
    """Owner 2026-12-16 (parent 16:50 Cairo): the cap is a share, not a count.

    An absolute 2 on a file of 131 fixtures said nothing: 2 of 131 is nothing, 2 of 3 is the whole file. The share is
    taken over the fixtures the build writes, and the age cap stays the real limit on one row.
    """

    def setUp(self):
        self._carry = dict(B.CARRY)
        B.CARRY.update({'rows': [], 'fixtures': 0, 'eligible': 0, 'refused_share': 0, 'refused_age': 0})

    def tearDown(self):
        B.CARRY.clear()
        B.CARRY.update(self._carry)

    def test_the_numbers(self):
        self.assertEqual(B.CARRY_MAX_SHARE, 0.25)
        self.assertEqual(B.CARRY_MAX_HOURS, 6)

    def test_a_build_of_four_fixtures_carries_at_most_one_row(self):
        # 25% of 4 is one row; 25% of 3 is zero, so a three-fixture build carries nothing and says it refused
        B.CARRY['fixtures'] = 4
        self.assertEqual(B.carry_from_prev(built_row(), prev_row(), PREV_DOC, NOW), 2)
        B.CARRY['fixtures'] = 3
        B.CARRY['rows'] = []
        self.assertEqual(B.carry_from_prev(built_row('k2'), prev_row('k2'), PREV_DOC, NOW), 0)
        self.assertEqual(B.CARRY['refused_share'], 1)

    def test_the_cap_grows_with_the_file(self):
        B.CARRY['fixtures'] = 40          # cap 10
        carried = 0
        for i in range(12):
            if B.carry_from_prev(built_row('k%d' % i), prev_row('k%d' % i), PREV_DOC, NOW):
                carried += 1
        self.assertEqual(carried, 10)
        self.assertEqual(B.CARRY['refused_share'], 2)

    def test_an_old_row_is_refused_by_the_age_and_counted_once(self):
        B.CARRY['fixtures'] = 40
        old = prev_row()
        old['checked_at'] = '2026-12-09T00:00:00Z'
        self.assertEqual(B.carry_from_prev(built_row(), old, PREV_DOC, NOW), 0)
        self.assertEqual(B.CARRY['refused_age'], 1)


if __name__ == '__main__':
    unittest.main()
