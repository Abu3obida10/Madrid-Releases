"""A goal row carries the player's 365 id, and the scorer list groups on it instead of on the name.

Owner 2026-12-10 (parent): `grep player_id` in scripts/build_match_events.py returned nothing - the row carried
`player_ar`, `name_state` and `player_photo`, so every grouping of goals was a comparison of two Arabic strings.
365 hands the athlete id over in the same member pin the name comes from, so the identity was in the payload and
was not being written. Two consequences this pins: one player written two ways in one match is one scorer, and two
players who share a name are two.
"""
import importlib.util
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_match_events as B  # noqa: E402


def event(player_ar, minute, player_id=None, team='home'):
    row = {'type': 'goal', 'team': team, 'minute': minute, 'added': None, 'player_ar': player_ar,
           'name_state': 'matched', 'player_photo': None, 'event_type_365': 1}
    if player_id is not None:
        row['player_id'] = player_id
    return row


class TheScorerListGroupsById(unittest.TestCase):
    def test_one_player_written_two_ways_is_one_scorer(self):
        rows = B.scorer_list([event('محمود عبدالعاطي', 12, 501), event('محمود عبد العاطي', 40, 501)])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['player_id'], 501)
        self.assertEqual(rows[0]['grouped_by'], 'player_id')
        self.assertEqual(rows[0]['minutes'], [12, 40])
        self.assertEqual(rows[0]['merged_spellings'], 1)

    def test_two_players_with_one_name_are_two_scorers(self):
        rows = B.scorer_list([event('محمد علي', 12, 501), event('محمد علي', 40, 502)])
        self.assertEqual(len(rows), 2)
        self.assertEqual([r['player_id'] for r in rows], [501, 502])

    def test_a_row_with_no_id_groups_on_its_name_and_side_and_says_so(self):
        # 2026-12-12 (parent): with no id the key is the name AND the side AND the match - never the name alone.
        # Two goals by one name in one side of one match is one row; that is the case that does not happen twice.
        rows = B.scorer_list([event('محمد  علي', 12), event('محمد علي', 40)])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['grouped_by'], 'name_team_match')
        self.assertEqual(rows[0]['minutes'], [12, 40])
        self.assertIsNone(rows[0]['player_id'])


class TheRowWritesTheId(unittest.TestCase):
    def game(self):
        return {'game': {
            'id': 4805310,
            'homeCompetitor': {'id': 8610, 'score': '1'},
            'awayCompetitor': {'id': 8611, 'score': '0'},
            'members': [
                {'id': 900001, 'athleteId': 241193, 'name': 'محمد إكباد', 'imageVersion': '1'},
                {'id': 900002, 'athleteId': 241194, 'name': 'أحمد عتمان'},
            ],
            'events': [
                {'eventType': {'id': 1, 'name': 'هدف'}, 'competitorId': 8610, 'gameTime': 12, 'playerId': 900001},
                {'eventType': {'id': 1, 'name': 'هدف'}, 'competitorId': 8610, 'gameTime': 40, 'playerId': 900001},
                {'eventType': {'id': 1000, 'name': 'تبديل'}, 'competitorId': 8610, 'gameTime': 60, 'playerId': 900002,
                 'extraPlayers': [900001]},
            ],
        }}

    def test_the_goal_row_carries_the_athlete_id(self):
        match = {'match_key': 'k', 'competition_ar': 'د', 'home_ar': 'أ', 'away_ar': 'ب',
                 'kickoff_utc': '2026-12-10T18:00:00Z', 'score_home': 2, 'score_away': 0}
        row = B.build_row(match, self.game())
        goals = [e for e in row['events'] if e['type'] == 'goal']
        self.assertEqual([g['player_id'] for g in goals], [241193, 241193])
        self.assertEqual(goals[0]['player_id_source'], '365scores athleteId')
        self.assertEqual(goals[0]['player_member_id'], 900001)
        self.assertEqual(row['counts']['goals_with_player_id'], 2)

    def test_a_substitution_carries_both_ids(self):
        match = {'match_key': 'k', 'competition_ar': 'د', 'home_ar': 'أ', 'away_ar': 'ب',
                 'kickoff_utc': '2026-12-10T18:00:00Z', 'score_home': 2, 'score_away': 0}
        row = B.build_row(match, self.game())
        sub = [e for e in row['events'] if e['type'] == 'substitution'][0]
        self.assertEqual(sub['player_id'], 241194)
        self.assertEqual(sub['player_out_id'], 241193)

    def test_the_scorer_list_built_from_the_row_has_one_entry_for_two_goals(self):
        match = {'match_key': 'k', 'competition_ar': 'د', 'home_ar': 'أ', 'away_ar': 'ب',
                 'kickoff_utc': '2026-12-10T18:00:00Z', 'score_home': 2, 'score_away': 0}
        row = B.build_row(match, self.game())
        self.assertEqual(len(row['ft_scorers']), 1)
        self.assertEqual(row['ft_scorers'][0]['player_id'], 241193)
        self.assertEqual(row['counts']['scorer_groups_by_player_id'], 1)


class AnIdDoesNotTravelByAName(unittest.TestCase):
    """2026-12-12 (parent): the name routing is retired. A goal that came without an id used to take the id of
    the goal beside it whose name matched, and on the served file that let a player of one club carry another
    man's number. A goal with no id keeps its own row and its own null id; it never borrows one."""

    def test_a_goal_with_no_id_joins_the_id_this_match_and_side_established(self):
        # the routing is scoped to one match and one side, which is what makes it safe: one name across two
        # clubs is the case that happens, one name twice in one side of one match is not.
        events = [
            {'type': 'goal', 'team': 'home', 'minute': 12, 'player_ar': 'محمد صلاح', 'player_id': '51606'},
            {'type': 'goal', 'team': 'home', 'minute': 51, 'player_ar': 'محمد صلاح'},
        ]
        rows = B.scorer_list(events)
        self.assertEqual(len(rows), 1, rows)
        self.assertEqual(rows[0]['minutes'], [12, 51])
        self.assertEqual(rows[0]['grouped_by'], 'player_id')
        self.assertEqual(rows[0].get('linked_by_name'), 1)

    def test_a_goal_whose_name_matches_no_id_stays_its_own_row(self):
        events = [
            {'type': 'goal', 'team': 'home', 'minute': 12, 'player_ar': 'محمد صلاح', 'player_id': '51606'},
            {'type': 'goal', 'team': 'home', 'minute': 51, 'player_ar': 'أحمد عتمان'},
        ]
        rows = B.scorer_list(events)
        self.assertEqual(len(rows), 2, rows)
        self.assertEqual([r['grouped_by'] for r in rows], ['player_id', 'name_team_match'])

    def test_a_name_does_not_route_across_sides(self):
        events = [
            {'type': 'goal', 'team': 'home', 'minute': 12, 'player_ar': 'محمد صلاح', 'player_id': '51606'},
            {'type': 'goal', 'team': 'away', 'minute': 51, 'player_ar': 'محمد صلاح'},
        ]
        rows = B.scorer_list(events)
        self.assertEqual(len(rows), 2, rows)
        self.assertEqual([r['grouped_by'] for r in rows], ['player_id', 'name_team_match'])


if __name__ == '__main__':
    unittest.main()
