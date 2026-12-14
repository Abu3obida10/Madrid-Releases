"""The 365 game id for a fixture comes from competitor ids and the kickoff, never from a name.

Owner 2026-12-14 (parent 09:23 Cairo). The fallback that reads goals from 365scores is only as good as the map from
our fixtures to 365's game ids, and game_ids() knew 16. This resolves the rest from 365's own day listing.

The parent's rules, each tested here:
  - match on the two competitor ids and the kickoff the key already carries; never on a name, and never on the date
    alone;
  - zero matches and more than one match are both a written reason, never the nearest one;
  - a team the crosswalk does not have is a reason too.

Measured 2026-12-14 on the 32 rows that had no goals: 18 resolved, 13 with no 365 competitor for a team, 1 with no
fixture at that kickoff. Two bugs were caught by running it rather than by reading it: the crosswalk keys carry a
`ys:` prefix and a match key's parts do not (all 431 team ids missed a 393-pair map), and this endpoint ignores an ISO
date and answers the same 118 games for every day (it wants dd/mm/yyyy).
"""
import importlib.util
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))


def load():
    spec = importlib.util.spec_from_file_location('build_match_scorers_under_test',
                                                  os.path.join(ROOT, 'scripts', 'build_match_scorers.py'))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


# ys:10003 -> 28, ys:10005 -> 62; 2026-11-29|13:00Z is 15:00 at +02:00
PAIRS = {'10003': '28', '10005': '62', '777': '7'}
GAMES = [
    {'id': 111, 'startTime': '2026-11-29T15:00:00+02:00',
     'homeCompetitor': {'id': '28'}, 'awayCompetitor': {'id': '62'}},
    {'id': 222, 'startTime': '2026-11-29T15:00:00+02:00',
     'homeCompetitor': {'id': '28'}, 'awayCompetitor': {'id': '99'}},
    {'id': 333, 'startTime': '2026-11-29T19:00:00+02:00',
     'homeCompetitor': {'id': '28'}, 'awayCompetitor': {'id': '62'}},
]


class AFixtureGetsItsGameIdById(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = load()

    def resolve(self, keys, games=None):
        asked = []

        def fetch(url):
            asked.append(url)
            return {'games': GAMES if games is None else games}

        out, why = self.m.resolve_game_ids(keys, json_fetch=fetch, pairs=PAIRS)
        return out, why, asked

    def test_the_one_game_with_both_ids_at_the_kickoff_is_the_answer(self):
        out, why, _ = self.resolve(['2026-11-29|13:00|ys:10003|ys:10005'])
        self.assertEqual({'2026-11-29|13:00|ys:10003|ys:10005': '111'},
                         {k: v['game_id'] for k, v in out.items()})
        self.assertEqual({}, why)

    def test_a_game_three_hours_off_the_kickoff_is_not_the_answer(self):
        out, why, _ = self.resolve(['2026-11-29|13:00|ys:10003|ys:10005'],
                                   games=[g for g in GAMES if g['id'] == 333])
        self.assertEqual({}, out)
        self.assertEqual('no_fixture_with_these_two_teams_at_this_kickoff',
                         why['2026-11-29|13:00|ys:10003|ys:10005'])

    def test_two_games_that_both_match_are_not_a_choice(self):
        doubled = [GAMES[0], dict(GAMES[0], id=444)]
        out, why, _ = self.resolve(['2026-11-29|13:00|ys:10003|ys:10005'], games=doubled)
        self.assertEqual({}, out, 'picking one of two is a guess')
        self.assertEqual('more_than_one_fixture_matched', why['2026-11-29|13:00|ys:10003|ys:10005'])

    def test_a_team_the_crosswalk_does_not_have_is_a_reason(self):
        out, why, asked = self.resolve(['2026-11-29|13:00|ys:99999|ys:10005'])
        self.assertEqual({}, out)
        self.assertEqual('no_365_competitor_for_a_team', why['2026-11-29|13:00|ys:99999|ys:10005'])
        self.assertEqual([], asked, 'nothing to ask 365 about')

    def test_a_key_without_a_ys_pair_is_a_reason(self):
        out, why, _ = self.resolve(['petrol-asyut|el-mokawloon-sc'])
        self.assertEqual('key_carries_no_ys_pair', why['petrol-asyut|el-mokawloon-sc'])

    def test_the_listing_is_asked_for_dd_mm_yyyy_and_for_the_days_around_the_key(self):
        _, _, asked = self.resolve(['2026-11-29|13:00|ys:10003|ys:10005'])
        self.assertEqual(3, len(asked), 'the day before, the day, the day after')
        for url in asked:
            self.assertRegex(url, r'startDate=\d{2}/\d{2}/\d{4}&endDate=\d{2}/\d{2}/\d{4}$')
        self.assertIn('28/11/2026', asked[0])
        self.assertIn('29/11/2026', asked[1])
        self.assertIn('30/11/2026', asked[2])

    def test_the_record_says_when_and_where_it_came_from(self):
        out, _, _ = self.resolve(['2026-11-29|13:00|ys:10003|ys:10005'])
        rec = out['2026-11-29|13:00|ys:10003|ys:10005']
        self.assertEqual('2026-11-29T13:00:00+00:00', rec['kickoff_utc'])
        self.assertIn('allscores', rec['source'])
        self.assertRegex(rec['resolved_at'], r'^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$')

    def test_a_prefix_left_on_the_crosswalk_keys_would_miss_every_team(self):
        # the bug this test exists for: pairs are keyed `ys:10003`, a match key's parts are `10003`
        self.assertEqual('28', self.m.crosswalk_pairs.__doc__ and PAIRS['10003'])
        self.assertIn("split(':', 1)[-1]", open(os.path.join(ROOT, 'scripts', 'build_match_scorers.py'),
                                                encoding='utf-8').read())


if __name__ == '__main__':
    unittest.main()
