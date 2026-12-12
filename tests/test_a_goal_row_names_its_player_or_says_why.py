"""A goal row carries the player's id, or carries the reason it has none.

Owner 2026-12-12 (parent): 748 of 984 goal rows in the served file carried no `player_id`, and 330 of those have
their athlete id inside `player_photo` (`.../Athletes/<athleteId>`) - a string the row already publishes. The rest
say why: the event named no player, the page prints no id, or the event carried no id for the player it named.
Nothing is filled from a name unless the match's own member block gives that name exactly one athlete.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_match_events as B  # noqa: E402


def goal(**kw):
    row = {'type': 'goal', 'team': 'home', 'minute': 12, 'added': None, 'player_ar': None,
           'name_state': 'matched', 'player_photo': None, 'event_type_365': 1}
    row.update(kw)
    return row


def game(*members):
    return {'game': {'id': 1, 'members': list(members)}}


class ThePhotoCarriesTheAthleteId(unittest.TestCase):
    def test_the_id_is_read_out_of_the_photo(self):
        row = goal(player_ar='ياسر أساني',
                   player_photo='https://imagecache.365scores.com/image/upload/v15/Athletes/77630')
        c = B.resolve_player_ids([row])
        self.assertEqual(row['player_id'], '77630')
        self.assertEqual(row['player_id_source'], '365scores photo athleteId')
        self.assertEqual(c['player_id_from_photo'], 1)
        self.assertNotIn('player_id_absent', row)

    def test_a_photo_with_no_athlete_id_fills_nothing(self):
        row = goal(player_ar='ياسر أساني', player_photo='https://imgs.ysscores.com/player/48/1.png')
        B.resolve_player_ids([row])
        self.assertNotIn('player_id', row)
        self.assertEqual(row['player_id_absent'], 'no_source_id')


class TheMembersBlockResolvesANameOnlyWhenItIsOneMan(unittest.TestCase):
    def test_one_athlete_for_the_name_is_the_id(self):
        g = game({'id': 900001, 'athleteId': 1439, 'name': 'ياسر أساني'})
        row = goal(player_ar='ياسر اسانى')
        c = B.resolve_player_ids([row], B.member_ids_by_name(g))
        self.assertEqual(row['player_id'], 1439)
        self.assertEqual(row['player_id_source'], '365scores members block')
        self.assertEqual(c['player_id_from_members_block'], 1)

    def test_two_athletes_for_one_name_is_not_an_identity(self):
        g = game({'id': 1, 'athleteId': 1439, 'name': 'محمد صلاح'},
                 {'id': 2, 'athleteId': 292462, 'name': 'محمد صلاح'})
        row = goal(player_ar='محمد صلاح', source='365scores')
        B.resolve_player_ids([row], B.member_ids_by_name(g))
        self.assertNotIn('player_id', row)
        self.assertEqual(row['player_id_absent'], 'no_player_id_on_event')

    def test_a_member_with_no_athlete_id_is_not_an_id(self):
        g = game({'id': 900001, 'name': 'ياسر أساني'})
        row = goal(player_ar='ياسر أساني')
        B.resolve_player_ids([row], B.member_ids_by_name(g))
        self.assertNotIn('player_id', row)


class AGoalWithNoIdSaysWhy(unittest.TestCase):
    def test_the_event_named_a_player_and_carried_no_id(self):
        row = goal(player_ar='أحمد عتمان', source='365scores')
        B.resolve_player_ids([row])
        self.assertEqual(row['player_id_absent'], 'no_player_id_on_event')

    def test_the_page_prints_no_id(self):
        row = goal(player_ar='محمود صلاح', state='single_source_ysscores')
        B.resolve_player_ids([row])
        self.assertEqual(row['player_id_absent'], 'no_source_id')

    def test_the_event_names_no_player(self):
        row = goal(state='live_ticks_365')
        B.resolve_player_ids([row])
        self.assertEqual(row['player_id_absent'], 'no_player_on_event')

    def test_every_absent_reason_is_one_of_the_named_ones(self):
        rows = [goal(player_ar='أ', source='365scores'), goal(player_ar='ب'), goal()]
        B.resolve_player_ids(rows)
        for r in rows:
            self.assertIn(r['player_id_absent'], B.PLAYER_ID_ABSENT)

    def test_a_row_that_has_an_id_is_not_touched(self):
        row = goal(player_ar='ياسر أساني', player_id=1439, player_id_source='365scores athleteId')
        B.resolve_player_ids([row])
        self.assertEqual(row['player_id'], 1439)
        self.assertEqual(row['player_id_source'], '365scores athleteId')
        self.assertNotIn('player_id_absent', row)


class ACarriedScorerListFollowsTheSameRule(unittest.TestCase):
    def test_a_name_grouped_list_is_rebuilt_by_id(self):
        carried = {'match_key': 'k', 'carried': True, 'events': [
            {'type': 'goal', 'team': 'home', 'minute': 12, 'player_ar': 'محمد صلاح',
             'player_photo': 'https://imagecache.365scores.com/image/upload/v1/Athletes/51606'},
            {'type': 'goal', 'team': 'home', 'minute': 51, 'player_ar': 'محمد صلاح'},
        ], 'ft_scorers': [{'team': 'home', 'player_ar': 'محمد صلاح', 'player_id': None,
                           'grouped_by': 'name', 'minutes': [12, 51]}]}
        c = B.rebuild_scorer_lists([carried])
        self.assertEqual(c['scorer_lists_rebuilt'], 1)
        self.assertEqual([s['grouped_by'] for s in carried['ft_scorers']], ['player_id'])
        self.assertEqual(carried['ft_scorers'][0]['minutes'], [12, 51])
        self.assertEqual(carried['scorers']['home'][0]['player_id'], '51606')

    def test_a_row_with_no_events_keeps_the_list_it_has(self):
        carried = {'match_key': 'k', 'ft_scorers': [{'team': 'home', 'player_ar': 'x', 'minutes': [3]}],
                   'scorers': {'home': [], 'away': []}}
        B.rebuild_scorer_lists([carried])
        self.assertEqual(carried['ft_scorers'], [{'team': 'home', 'player_ar': 'x', 'minutes': [3]}])


if __name__ == '__main__':
    unittest.main()
