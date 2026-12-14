"""A team the crosswalk does not know is learned from a fixture whose other team it does know.

Owner 2026-12-14 (parent 09:29 Cairo): the crosswalk carries 393 pairs, and the fixtures that still have no goals
carry teams it does not know, so the game cannot be looked up by its two competitor ids. A fixture with one known
team is an anchor - 365's own day listing carries the game, the known side keeps its id on both sides, and the other
competitor id in that game is the unknown team's id.

Each pair is written with the fixture it came from. The rules tested here are the ones that keep this from becoming
a guess:
  - the anchor is the known team's id and the kickoff, never a name;
  - zero candidates and disagreeing candidates are both a written reason, never the nearest one;
  - a fixture with both teams unknown is a reason, not a search.
"""
import importlib.util
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))


def load():
    spec = importlib.util.spec_from_file_location(
        'bms_pairs', os.path.join(ROOT, 'scripts', 'build_match_scorers.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


M = load()
NOW = '2026-12-14T07:40:00Z'


def game(gid, home, away, start):
    return {'id': gid, 'homeCompetitor': {'id': home}, 'awayCompetitor': {'id': away}, 'startTime': start}


def listing(*games):
    return lambda url: {'games': list(games)}


class ATeamIdIsLearnedFromItsFixture(unittest.TestCase):
    def test_the_other_competitor_in_the_anchored_game_is_the_unknown_team(self):
        pairs = {'11': '911'}                      # our team 11 -> 365 competitor 911
        keys = ['2026-12-10|20:00|ys:11|ys:77']
        got, ev, why = M.learn_team_pairs(keys, pairs=pairs,
                                          json_fetch=listing(game(555, 911, 7777, '2026-12-10T22:00:00+02:00')),
                                          now=NOW)
        self.assertEqual(got, {'77': '7777'})
        self.assertEqual(why, {})
        self.assertEqual(ev['77']['from_fixture'], '2026-12-10|20:00|ys:11|ys:77')
        self.assertEqual(ev['77']['game_id'], '555')
        self.assertEqual(ev['77']['c365'], '7777')
        self.assertEqual(ev['77']['resolved_at'], NOW)

    def test_the_unknown_team_can_be_the_home_side_too(self):
        pairs = {'22': '922'}
        got, _ev, _why = M.learn_team_pairs(['2026-12-10|20:00|ys:88|ys:22'], pairs=pairs,
                                            json_fetch=listing(game(556, 8888, 922, '2026-12-10T22:00:00+02:00')),
                                            now=NOW)
        self.assertEqual(got, {'88': '8888'})

    def test_a_game_at_another_kickoff_is_not_the_fixture(self):
        pairs = {'11': '911'}
        got, _ev, why = M.learn_team_pairs(['2026-12-10|20:00|ys:11|ys:77'], pairs=pairs,
                                           json_fetch=listing(game(555, 911, 7777, '2026-12-10T17:00:00+02:00')),
                                           now=NOW)
        self.assertEqual(got, {})
        self.assertEqual(why['77'], 'no_fixture_with_the_known_team_at_this_kickoff')

    def test_two_different_candidates_is_a_reason_not_a_pick(self):
        pairs = {'11': '911'}
        got, _ev, why = M.learn_team_pairs(['2026-12-10|20:00|ys:11|ys:77'], pairs=pairs,
                                           json_fetch=listing(game(555, 911, 7777, '2026-12-10T22:00:00+02:00'),
                                                              game(556, 911, 7778, '2026-12-10T22:00:00+02:00')),
                                           now=NOW)
        self.assertEqual(got, {})
        self.assertEqual(why['77'], 'more_than_one_candidate_competitor')

    def test_the_same_candidate_twice_is_one_candidate(self):
        pairs = {'11': '911'}
        got, _ev, _why = M.learn_team_pairs(['2026-12-10|20:00|ys:11|ys:77'], pairs=pairs,
                                            json_fetch=listing(game(555, 911, 7777, '2026-12-10T22:00:00+02:00'),
                                                               game(555, 911, 7777, '2026-12-10T22:00:00+02:00')),
                                            now=NOW)
        self.assertEqual(got, {'77': '7777'})

    def test_both_teams_unknown_is_a_reason_not_a_search(self):
        got, ev, why = M.learn_team_pairs(['2026-12-10|20:00|ys:55|ys:77'], pairs={}, json_fetch=listing(), now=NOW)
        self.assertEqual(got, {})
        self.assertEqual(ev, {})
        self.assertEqual(why['2026-12-10|20:00|ys:55|ys:77'], 'both_teams_unknown')

    def test_a_fixture_whose_teams_are_all_known_is_not_asked_about(self):
        got, ev, why = M.learn_team_pairs(['2026-12-10|20:00|ys:11|ys:22'], pairs={'11': '911', '22': '922'},
                                          json_fetch=listing(), now=NOW)
        self.assertEqual((got, ev, why), ({}, {}, {}))

    def test_no_listing_is_a_reason(self):
        got, _ev, why = M.learn_team_pairs(['2026-12-10|20:00|ys:11|ys:77'], pairs={'11': '911'},
                                           json_fetch=lambda url: None, now=NOW)
        self.assertEqual(got, {})
        self.assertEqual(why['77'], 'no_day_listing_from_365')


class TheLearnedPairsAreRead(unittest.TestCase):
    def test_a_learned_pair_reaches_the_crosswalk_without_editing_the_repos_own_map(self):
        import json as _j
        import tempfile
        pairs = M.crosswalk_pairs()
        path = os.path.join(ROOT, 'data', 'team_pairs_learned.json')
        if not os.path.exists(path):
            self.skipTest('no learned pairs file yet')
        learned = _j.load(open(path, encoding='utf-8'))
        if not learned.get('pairs'):
            self.skipTest('the learned file is empty')
        for p in learned['pairs']:
            self.assertEqual(pairs[str(p['ys_id']).split(':', 1)[-1]], str(p['c365']), p['ys_id'])

    def test_the_repos_own_pair_wins_over_a_learned_one(self):
        real = M.crosswalk_pairs()
        path = os.path.join(ROOT, 'data', 'team_pairs_learned.json')
        if not os.path.exists(path):
            self.skipTest('no learned pairs file yet')
        learned = json.load(open(path, encoding='utf-8')) if False else None
        # a learned pair never overwrites a pair the repo already holds: the map is a person's work
        repo = json.load(open(M.CROSSWALK, encoding='utf-8'))
        repo_pairs = {str(p.get('ys_id')).split(':', 1)[-1]: str(p.get('c365')) for p in repo.get('pairs') or []}
        for k, v in repo_pairs.items():
            self.assertEqual(real[k], v, k)


if __name__ == '__main__':
    unittest.main(verbosity=2)
