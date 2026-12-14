"""When the ysscores page cannot be read, the goals come from 365scores - and never a guessed name.

Owner 2026-12-14 (parent 09:20 Cairo). ysscores answers 403 to every egress that is not a browser: measured from the
worker, from a GitHub runner and from an unrelated sandbox, on three match ids. The scorer lane's only goal source is
that page, so the job recorded `no_page`, exited 0, and nine scheduled runs committed nothing while nothing failed
(match_scorers.json last written 2026-12-13T14:10:36Z against a two-hour cron).

365scores' game detail answers 200 and carries the same events: eventType.name "هدف" with subTypeName
"هدف ميداني" / "ركلة جزاء", gameTime, competitorId and playerId - but no player name. The name comes from this
repo's own player_names_ar.json by athlete_id (7,717 entries, the map refill_scorer_names.py maintains). The parent's
conditions, each tested here: the fallback only where the page could not be read; a goal whose athlete is not in the
map carries player None and name_reason "source_has_no_name"; no name is invented or fetched from anywhere else; and
a row that came from the fallback says so.
"""
import importlib.util
import json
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


PAYLOAD = {'game': {
    'homeCompetitor': {'id': 10}, 'awayCompetitor': {'id': 2220},
    'events': [
        {'competitorId': 10, 'playerId': 3183310, 'gameTime': 16.0, 'gameTimeDisplay': "16'",
         'eventType': {'id': 1, 'name': 'هدف', 'subTypeName': 'هدف ميداني'}},
        {'competitorId': 2220, 'playerId': 77024790, 'gameTime': 45.0,
         'eventType': {'id': 1, 'name': 'هدف', 'subTypeName': 'ركلة جزاء'}},
        {'competitorId': 10, 'playerId': 50752231, 'gameTime': 60.0,
         'eventType': {'id': 11, 'name': 'هدف', 'subTypeName': 'Var'}},
        {'competitorId': 10, 'playerId': 1, 'gameTime': 70.0,
         'eventType': {'id': 2, 'name': 'بطاقة صفراء', 'subTypeId': -1}},
        {'competitorId': 2220, 'playerId': 2, 'eventType': {'id': 1, 'name': 'هدف', 'subTypeName': 'هدف ميداني'}},
    ]}}

NAMES = {'3183310': 'يورجن ستراند لارسن', '50752231': 'كوينتن تيمبر'}


class AReadablePageIsNotReplaced(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = load()

    def test_the_payload_becomes_goals_in_the_shape_the_rest_of_the_build_uses(self):
        gs = self.m.goals_from_365(PAYLOAD, names=NAMES)
        self.assertEqual(3, len(gs), 'two goals and one disallowed; the card and the goal with no minute are not goals')
        self.assertEqual({'side', 'minute', 'type', 'player', 'photo', 'assist', 'name_reason', 'source'}, set(gs[0].keys()))
        self.assertEqual(['home', 'away', 'home'], [g['side'] for g in gs])
        self.assertEqual([16, 45, 60], [g['minute'] for g in gs])

    def test_a_goal_takes_its_type_from_the_subtype(self):
        gs = self.m.goals_from_365(PAYLOAD, names=NAMES)
        self.assertEqual(['normal', 'penalty', 'disallowed'], [g['type'] for g in gs])
        self.assertEqual(1, self.m.goal_count(gs, 'home'), 'a disallowed goal does not count')
        self.assertEqual(1, self.m.goal_count(gs, 'away'))

    def test_a_known_athlete_gets_the_repos_own_name(self):
        gs = self.m.goals_from_365(PAYLOAD, names=NAMES)
        self.assertEqual('يورجن ستراند لارسن', gs[0]['player'])
        self.assertIsNone(gs[0]['name_reason'])

    def test_an_athlete_the_map_does_not_have_is_null_with_a_reason(self):
        gs = self.m.goals_from_365(PAYLOAD, names=NAMES)
        self.assertIsNone(gs[1]['player'], 'the payload has no name and the map has no athlete 77024790')
        self.assertEqual('source_has_no_name', gs[1]['name_reason'])

    def test_no_name_is_ever_invented(self):
        gs = self.m.goals_from_365(PAYLOAD, names={})
        self.assertEqual([None, None, None], [g['player'] for g in gs])
        self.assertEqual(['source_has_no_name'] * 3, [g['name_reason'] for g in gs])

    def test_a_payload_with_no_game_is_no_goals_not_an_error(self):
        self.assertEqual([], self.m.goals_from_365({}))
        self.assertEqual([], self.m.goals_from_365(None))

    def test_the_list_the_other_source_printed_is_written_on_the_row(self):
        # the hold on a row may only be cleared against the list the other source actually printed, so that list has
        # to survive the run that read it
        src = open(os.path.join(ROOT, 'scripts', 'build_match_scorers.py'), encoding='utf-8').read()
        self.assertIn("row['scorers_365'] = [", src)
        self.assertIn("'minute': g.get('minute')", src)

    def test_the_row_says_it_came_from_the_fallback(self):
        src = open(os.path.join(ROOT, 'scripts', 'build_match_scorers.py'), encoding='utf-8').read()
        self.assertIn("row['fallback'] = '365'", src)
        self.assertIn("row['fallback_reason'] = 'ys_page_unreadable'", src)
        # and only where the page produced nothing: every call site sits behind a page that gave no goals, or behind a
        # fixture that has no ysscores id at all
        self.assertEqual(4, src.count('fallback_goals('), 'the definition and its three call sites: no ysscores id, the read lane stopped, and a page that gave no goals')
        self.assertLess(src.index('gs = goals(page, include_disallowed=True) if page else []'),
                        src.index('gs = fallback_goals(row, key, gids, fetch, get, pace, budget, stats)', src.index('gs = goals(page')))


if __name__ == '__main__':
    unittest.main()
