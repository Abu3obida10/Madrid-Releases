#!/usr/bin/env python3
"""The centre drops a row with no kickoff_utc, and marks a score its own events contradict when no page was read."""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'scripts'))
import build_match_center as bmc  # noqa: E402


def _row(key='k1', sh=2, sa=0, status='finished', **kw):
    rec = {'match_key': key, 'status': status, 'score_home': sh, 'score_away': sa}
    rec.update(kw)
    return rec


def _ev(key='k1', goals=2, withheld=False):
    rec = {'match_key': key, 'events': [{'type': 'goal'}] * goals}
    if withheld:
        rec['events_withheld'] = {'events_total': goals, 'score_total': 2}
        rec['events'] = []
    return rec


class DroppingRowsWithNoKickoff(unittest.TestCase):

    def test_a_row_with_no_kickoff_is_dropped_and_named(self):
        rows = [_row('a', kickoff_utc='2026-12-14T18:00:00Z'), _row('b')]
        dropped = bmc.drop_rows_without_a_kickoff(rows)
        self.assertEqual([r['match_key'] for r in rows], ['a'])
        self.assertEqual([d['match_key'] for d in dropped], ['b'])

    def test_nothing_is_dropped_when_every_row_has_a_kickoff(self):
        rows = [_row('a', kickoff_utc='2026-12-14T18:00:00Z')]
        self.assertEqual(bmc.drop_rows_without_a_kickoff(rows), [])
        self.assertEqual(len(rows), 1)


class MarkingAScoreItsEventsDeny(unittest.TestCase):

    def test_a_contradicted_score_with_no_page_is_marked(self):
        rows = [_row()]
        n = bmc.mark_a_score_its_events_contradict(rows, [_ev(goals=4)])
        self.assertEqual(n, 1)
        self.assertFalse(rows[0]['score_verified'])
        self.assertEqual(rows[0]['score_unproven']['events_total'], 4)
        self.assertEqual(rows[0]['score_unproven']['score_total'], 2)
        self.assertEqual(rows[0]['score_unproven']['state'], 'events_disagree')

    def test_a_page_read_settles_it_and_the_mark_stays(self):
        rows = [_row(score_read_url='https://example/page', score_verified=True)]
        self.assertEqual(bmc.mark_a_score_its_events_contradict(rows, [_ev(goals=4)]), 0)
        self.assertTrue(rows[0]['score_verified'])

    def test_events_that_add_up_are_left_alone(self):
        rows = [_row()]
        self.assertEqual(bmc.mark_a_score_its_events_contradict(rows, [_ev(goals=2)]), 0)
        self.assertNotIn('score_unproven', rows[0])

    def test_a_withheld_list_is_not_a_contradiction(self):
        rows = [_row()]
        self.assertEqual(bmc.mark_a_score_its_events_contradict(rows, [_ev(goals=4, withheld=True)]), 0)

    def test_a_row_with_no_events_row_is_left_alone(self):
        rows = [_row()]
        self.assertEqual(bmc.mark_a_score_its_events_contradict(rows, []), 0)


if __name__ == '__main__':
    unittest.main()
