#!/usr/bin/env python3
"""A centre list longer than its score is withheld with its numbers, the same rule as a short one."""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'scripts'))
import build_match_center as bmc  # noqa: E402


def _row(home, away, sh, sa):
    return {'match_key': 'k', 'status': 'finished', 'score_home': sh, 'score_away': sa,
            'scorers': {'home': [{'player': 'x%d' % i} for i in range(home)],
                        'away': [{'player': 'y%d' % i} for i in range(away)]}}


class TheLongList(unittest.TestCase):

    def test_a_list_longer_than_the_score_is_cleared_and_named(self):
        rows = [_row(4, 0, 2, 0)]
        bmc.annotate_goals_state(rows)
        self.assertEqual(rows[0]['scorers'], {'home': [], 'away': []})
        self.assertEqual(rows[0]['goals_withheld']['list_total'], 4)
        self.assertEqual(rows[0]['goals_withheld']['score_total'], 2)
        self.assertEqual(rows[0]['goals_withheld']['reason'], 'goals_exceed_the_score')
        self.assertIn('goals_exceed_the_score', rows[0]['absent']['goals.home'])
        self.assertEqual(rows[0]['goals_state'], 'not_recorded')

    def test_a_list_that_adds_up_keeps_its_names(self):
        rows = [_row(2, 1, 2, 1)]
        bmc.annotate_goals_state(rows)
        self.assertEqual(len(rows[0]['scorers']['home']), 2)
        self.assertEqual(rows[0]['goals_state'], 'recorded')

    def test_the_short_case_still_works(self):
        rows = [_row(1, 0, 2, 1)]
        bmc.annotate_goals_state(rows)
        self.assertEqual(rows[0]['goals_withheld']['reason'], 'goals_incomplete')


if __name__ == '__main__':
    unittest.main()
