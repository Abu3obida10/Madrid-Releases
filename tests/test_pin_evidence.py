"""The pin rule: an identity, or a written refusal.

Owner 2026-12-12 (parent): the details frame showed Trabzonspor 0-1 while the match ended 2-0, because the pin read
365scores game 4828867 (Saportalo v Red Star) for our fixture ys:9752 x ys:7758 (Trabzonspor v Yablonec) - same
competition, same kickoff minute. These tests pin the two halves of the rule that stops it: an id on both sides, or
a refusal with its reason on the row.

The cases are the ones the published lane actually contained on 2026-12-12, so a change that starts accepting a
name-similar pair, or that silently drops a refused number without saying why, fails here.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'scripts'))

import pin_evidence as P  # noqa: E402


def a_tick(*ids):
    return {'seen_by': [{'source': '365:%s' % i} for i in ids]}


def a_row(key, source='live-lane/365scores', home=0, away=1, ys=(9752, 7758)):
    return {
        'match_key': key, 'status': 'finished', 'score_home': home, 'score_away': away,
        'ys_home_team_id': ys[0], 'ys_away_team_id': ys[1],
        'score': {'home': home, 'away': away, 'source': source},
        'score_source': source,
    }


class TheIdentityIsAnIdNotAName(unittest.TestCase):
    def test_the_two_sides_carrying_their_own_ids_is_the_only_accept(self):
        self.assertEqual((True, None), P.team_evidence(9752, 7758, 9752, 7758))

    def test_a_name_similar_pair_with_different_ids_is_refused(self):
        # Trabzonspor v Yablonec pinned to Saportalo v Red Star: the pair the pin accepted on a name.
        ok, why = P.team_evidence(9752, 7758, 5111, 6222)
        self.assertFalse(ok)
        self.assertIn('not this fixture', why)

    def test_a_fixture_with_no_team_id_is_refused_rather_than_weakened(self):
        ok, why = P.team_evidence(None, 7758, 9752, 7758)
        self.assertFalse(ok)
        self.assertIn('no team id', why)

    def test_a_game_with_no_competitor_id_is_refused(self):
        ok, why = P.team_evidence(9752, 7758, 9752, None)
        self.assertFalse(ok)
        self.assertIn('no competitor id', why)

    def test_no_ids_on_either_side_is_a_refusal_not_a_pass(self):
        self.assertFalse(P.team_evidence(None, None, None, None)[0])

    def test_ids_are_compared_as_numbers_not_strings(self):
        self.assertEqual((True, None), P.team_evidence('9752', '7758', 9752, 7758))


class OneGameIsOneFixture(unittest.TestCase):
    def test_a_tick_with_one_game_id_has_id_evidence(self):
        self.assertEqual((True, None), P.id_evidence(a_tick(4828867)))

    def test_a_tick_with_no_game_id_is_refused(self):
        ok, why = P.id_evidence({'seen_by': []})
        self.assertFalse(ok)
        self.assertIn('no 365scores game id', why)

    def test_a_pin_that_changed_its_mind_mid_match_is_refused(self):
        # the shape measured on 2026-12-08|20:00|ys:10252|ys:9847: 4903871 six times, then 4828406 once
        ok, why = P.id_evidence(a_tick(4903871, 4903871, 4828406))
        self.assertFalse(ok)
        self.assertIn('changed its mind', why)

    def test_an_id_claimed_by_a_second_fixture_is_refused_on_both(self):
        ok, why = P.id_evidence(a_tick(4789405), ['2026-12-12|16:00|ys:101918|ys:101916'])
        self.assertFalse(ok)
        self.assertIn('one game is one fixture', why)


class ARefusalIsWrittenOnTheRow(unittest.TestCase):
    def test_the_row_keeps_its_identity_and_loses_the_number_with_a_reason(self):
        live = {'rows': [a_row('k1')]}
        lane = {'matches': {'k1': a_tick(4828867, 4828406)}}
        refused, unverified, kept = P.refuse(live, lane)
        self.assertEqual(1, len(refused))
        self.assertEqual([], unverified)
        self.assertEqual(0, kept)
        row = live['rows'][0]
        self.assertEqual('k1', row['match_key'], 'the fixture is real and stays')
        self.assertIsNone(row['score_home'], 'the number the lane cannot vouch for goes')
        self.assertIsNone(row['score_away'])
        self.assertIn('pin refused', row['score']['cleared'])
        self.assertEqual(['4828867', '4828406'], row['score_refused_pin']['game_ids'])

    def test_a_row_scored_by_another_source_is_not_touched(self):
        live = {'rows': [a_row('k1', source='filgoal')]}
        refused, unverified, kept = P.refuse(live, {'matches': {'k1': a_tick(1)}})
        self.assertEqual([], refused)
        self.assertEqual([], unverified)
        self.assertEqual(0, kept)
        self.assertEqual(0, live['rows'][0]['score_home'])

    def test_a_read_with_no_competitor_ids_is_kept_and_marked_not_silently_trusted(self):
        # the worker publishes no competitor id yet: absent is not wrong, so the number stays and the row says the
        # read could not be identified. The count is what makes the gap visible.
        live = {'rows': [a_row('k1')]}
        refused, unverified, kept = P.refuse(live, {'matches': {'k1': a_tick(4828867)}})
        self.assertEqual([], refused)
        self.assertEqual(['k1'], unverified)
        self.assertEqual(1, kept)
        self.assertEqual(0, live['rows'][0]['score_home'], 'kept means kept')
        self.assertEqual(['4828867'], live['rows'][0]['pin_unverified']['game_ids'])

    def test_a_pin_carrying_competitor_ids_is_judged_on_them(self):
        live = {'rows': [a_row('k1')]}
        good = {'seen_by': [{'source': '365:4828867', 'home_id': 9752, 'away_id': 7758}]}
        refused, unverified, kept = P.refuse(live, {'matches': {'k1': good}})
        self.assertEqual([], refused)
        self.assertEqual([], unverified)
        self.assertEqual(1, kept)

    def test_a_pin_carrying_the_wrong_competitor_ids_is_refused(self):
        live = {'rows': [a_row('k1')]}
        wrong = {'seen_by': [{'source': '365:4828867', 'home_id': 5111, 'away_id': 6222}]}
        refused, unverified, kept = P.refuse(live, {'matches': {'k1': wrong}})
        self.assertEqual(1, len(refused))
        self.assertIn('not this fixture', refused[0][1])
        self.assertIsNone(live['rows'][0]['score_home'])


if __name__ == '__main__':
    unittest.main()
