import unittest, sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'scripts'))
from live_from_lane import apply_lane

def row(k, **kw):
    r = {'match_key': k, 'status': 'delayed', 'minute': None, 'score_home': None, 'score_away': None,
         'channel_ar': 'X', 'commentator_ar': 'Y'}
    r.update(kw); return r

class T(unittest.TestCase):
    def test_live_single(self):
        live = {'rows': [row('a')]}
        lane = {'generated_utc': 'Z', 'matches': {'a': {'status': 'LIVE', 'minute_text': "35'", 'home_goals': 3, 'away_goals': 0,
                'confidence': {'score': 'single'}, 'status_source': '365scores'}}}
        self.assertEqual(apply_lane(live, lane, 'N'), 1)
        r = live['rows'][0]
        self.assertEqual((r['status'], r['minute'], r['score_home'], r['score_away']), ('live', "35'", 3, 0))
        self.assertEqual((r['channel_ar'], r['commentator_ar']), ('X', 'Y'))
    def test_disputed_keeps_score(self):
        live = {'rows': [row('a', score_home=1, score_away=1)]}
        lane = {'matches': {'a': {'status': 'LIVE', 'minute_text': "9'", 'home_goals': 5, 'away_goals': 5, 'confidence': {'score': 'disputed'}}}}
        apply_lane(live, lane, 'N')
        self.assertEqual(live['rows'][0]['score_home'], 1)
        self.assertFalse(live['rows'][0]['score_is_current'])
    def test_ft_and_unknown_row(self):
        live = {'rows': [row('a', status='live', minute="80'"), row('b')]}
        lane = {'matches': {'a': {'status': 'FT', 'home_goals': 2, 'away_goals': 1, 'confidence': {'score': 'confirmed'}}}}
        apply_lane(live, lane, 'N')
        self.assertEqual((live['rows'][0]['status'], live['rows'][0]['minute']), ('finished', None))
        self.assertEqual(live['rows'][1]['status'], 'delayed')

if __name__ == '__main__': unittest.main()


class ResolveNames(unittest.TestCase):
    def test_fill(self):
        from scripts.live_from_lane import resolve_goal_names
        lane = {'matches': {'k': {'events': [
            {'type': 'goal', 'minute': 8, 'player': None, 'id': '365/1'},
            {'type': 'goal', 'minute': 30, 'player': 'Arabic', 'id': '365/1'}]}}}
        game = {'members': [[{'id': 5, 'name': 'Cunha'}], {'id': 6, 'name': 'Bruno'}],
                'events': [{'eventType': {'id': 1}, 'gameTime': 8, 'playerId': 5, 'extraPlayers': [6]}]}
        n = resolve_goal_names(lane, fetch=lambda g: game, sleep=0)
        e = lane['matches']['k']['events']
        self.assertEqual(n, 1)
        self.assertEqual((e[0]['player'], e[0]['assist_name']), ('Cunha', 'Bruno'))
        self.assertEqual(e[1]['player'], 'Arabic')
