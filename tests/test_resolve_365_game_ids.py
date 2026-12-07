"""The 365 game id is only written when the evidence proves it, and a rejected fixture keeps none.

Owner 2026-12-07 (parent): "If the resolver cannot find the id with confidence, leave reason_ar absent rather than
attach a reason to the wrong fixture. A wrong reason on a good goal is worse than no reason at all. And record the
resolved id on the fixture so the next pass does not re-resolve."

These tests inject the centre, the crosswalk and the day's fixture list, so the rules are exercised without a request.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import resolve_365_game_ids as R

KEY = '2026-12-05|16:00|chelsea-fc|liverpool-fc'
ROW = {'match_key': KEY, 'date': '2026-12-05', 'kickoff_utc': '2026-12-05T16:00:00Z',
       'home_name_ar': 'تشيلسي', 'away_name_ar': 'ليفربول', 'ys_match_id': '111',
       'scorers': [{'side': 'home', 'minute': 20, 'type': 'disallowed'}]}
CENTRE = {'matches': [{'match_key': '2026-12-05|16:00|ys:11|ys:22', 'date': '2026-12-05',
                       'home_ar': 'تشيلسي', 'away_ar': 'ليفربول', 'home_team_id': 11, 'away_team_id': 22,
                       'source_url': 'https://www.ysscores.com/ar/match/111/x'}]}


def _game(gid, h, a, start='2026-12-05T16:00:00+02:00'):
    return {'id': gid, 'startTime': start, 'homeCompetitor': {'id': h}, 'awayCompetitor': {'id': a}}


class Resolver(unittest.TestCase):
    def _run(self, games, cross=None, row=None):
        cache = {'2026-12-05': (games, {})}
        out, st = R.resolve([row or dict(ROW)], centre=CENTRE, cross=cross or {'pairs': []}, cache=cache)
        return out[0], st

    def test_the_crosswalk_is_enough_and_costs_no_request(self):
        cross = {'pairs': [
            {'ys_id': 'ys:11', 'c365': '7', 'evidence': {'match_key': '2026-12-05|16:00|ys:11|ys:22',
                                                         'side': 'home', 'game_id': '555'}},
            {'ys_id': 'ys:22', 'c365': '8', 'evidence': {'match_key': '2026-12-05|16:00|ys:11|ys:22',
                                                         'side': 'away', 'game_id': '555'}},
        ]}
        row, st = self._run([], cross=cross)
        self.assertEqual(row['game_365_id'], '555')
        self.assertEqual(row['game_365_via'], 'crosswalk')
        self.assertEqual(row['game_365_state'], 'resolved')

    def test_one_side_of_the_crosswalk_is_not_enough(self):
        # the crosswalk proves one team only, so the day list cannot be filtered by both ids: no id is written
        cross = {'pairs': [{'ys_id': 'ys:11', 'c365': '7', 'evidence': {
            'match_key': '2026-12-05|16:00|ys:11|ys:22', 'side': 'home', 'game_id': '555'}}]}
        row, _ = self._run([_game(555, 7, 8)], cross=cross)
        self.assertNotIn('game_365_id', row)
        self.assertEqual(row['game_365_state'], 'no_crosswalk')

    def test_the_day_list_resolves_when_both_ids_and_the_kickoff_line_up(self):
        cross = {'pairs': [{'ys_id': 'ys:11', 'c365': '7', 'evidence': {}},
                           {'ys_id': 'ys:22', 'c365': '8', 'evidence': {}}]}
        row, st = self._run([_game(555, 7, 8)], cross=cross)
        self.assertEqual(row['game_365_id'], '555')
        self.assertEqual(row['game_365_via'], 'allscores')

    def test_two_candidates_are_a_rejection_not_a_pick(self):
        cross = {'pairs': [{'ys_id': 'ys:11', 'c365': '7', 'evidence': {}},
                           {'ys_id': 'ys:22', 'c365': '8', 'evidence': {}}]}
        row, _ = self._run([_game(555, 7, 8), _game(556, 7, 8)], cross=cross)
        self.assertNotIn('game_365_id', row)
        self.assertEqual(row['game_365_state'], 'ambiguous')

    def test_a_kickoff_outside_the_minute_is_not_the_same_fixture(self):
        cross = {'pairs': [{'ys_id': 'ys:11', 'c365': '7', 'evidence': {}},
                           {'ys_id': 'ys:22', 'c365': '8', 'evidence': {}}]}
        row, _ = self._run([_game(555, 7, 8, start='2026-12-05T20:00:00+02:00')], cross=cross)
        self.assertNotIn('game_365_id', row)
        self.assertEqual(row['game_365_state'], 'not_found')

    def test_nothing_known_is_recorded_as_no_crosswalk(self):
        row, _ = self._run([], cross={'pairs': []})
        self.assertNotIn('game_365_id', row)
        self.assertEqual(row['game_365_state'], 'no_crosswalk')

    def test_a_resolved_row_is_never_re_resolved(self):
        settled = dict(ROW, game_365_id='999', game_365_state='resolved', game_365_via='crosswalk')
        out, st = R.resolve([settled], centre=CENTRE, cross={'pairs': []}, cache={})
        self.assertEqual(out[0]['game_365_id'], '999')
        self.assertEqual(st['already'], 1)


if __name__ == '__main__':
    unittest.main()
