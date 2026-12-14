"""Every goal row in a details document carries `player_id`, and nothing else on the row moves.

Owner 2026-12-13 (parent): measured on the served set, 2,048 of 2,071 goal rows had no `player_id` key at all - the
id sat inside the photo path. A reader that wants to join a goal to a player should not have to parse a URL, and a
document built before the field existed should not read as "this goal has no player".
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import materialise_goal_player_ids as m  # noqa: E402

KEY = '2026-12-01|10:00|ys:1|ys:2'
DOC = {'match_key': KEY, 'score': {'home': 2, 'away': 1},
       'goals': [
           {'minute': 10, 'team': 'home', 'player_ar': 'أحمد علي',
            'player_photo': 'https://imgs.ysscores.com/player/48/1.png', 'type': 'goal'},
           {'minute': 20, 'team': 'home', 'player_ar': 'محمد حسن',
            'player_photo': 'https://imagecache.365scores.com/image/upload/v1/Athletes/6001',
            'type': 'goal'},
           {'minute': 30, 'team': 'away', 'player_ar': 'لاعب بلا صورة',
            'player_photo': None, 'type': 'goal'},
       ]}
EVENTS = {'matches': [{'match_key': KEY, 'events': [
    {'type': 'goal', 'team': 'home', 'minute': 10, 'player_ar': 'أحمد علي', 'player_id': '5001'},
]}]}


class MaterialiseTest(unittest.TestCase):
    def run_it(self, doc=None, events=None):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        md = os.path.join(d, 'match_details')
        os.makedirs(md)
        with open(os.path.join(md, 'x.json'), 'w', encoding='utf-8') as fh:
            json.dump(doc or DOC, fh, ensure_ascii=False)
        ev = os.path.join(d, 'match_events.json')
        with open(ev, 'w', encoding='utf-8') as fh:
            json.dump(events or EVENTS, fh, ensure_ascii=False)
        m.main(['--details-dir', md, '--events', ev, '--write'])
        with open(os.path.join(md, 'x.json'), encoding='utf-8') as fh:
            return json.load(fh)

    def test_every_goal_gets_the_key(self):
        out = self.run_it()
        for g in out['goals']:
            self.assertIn('player_id', g)

    def test_the_events_lane_answers_first_then_the_photo_path(self):
        out = self.run_it()
        self.assertEqual(out['goals'][0]['player_id'], '5001')
        self.assertEqual(out['goals'][0]['player_id_source'], 'match_events.json player_id')
        self.assertEqual(out['goals'][1]['player_id'], '6001')
        self.assertEqual(out['goals'][1]['player_id_source'], '365sports photo path')
        self.assertIsNone(out['goals'][2]['player_id'])
        self.assertIsNone(out['goals'][2]['player_id_source'])

    def test_nothing_else_on_the_row_moves(self):
        out = self.run_it()
        for got, was in zip(out['goals'], DOC['goals']):
            for k in ('minute', 'team', 'player_ar', 'player_photo', 'type'):
                self.assertEqual(got[k], was[k])
        self.assertEqual(out['score'], DOC['score'])
        self.assertEqual(out['match_key'], KEY)

    def test_an_id_the_row_already_has_is_kept(self):
        doc = json.loads(json.dumps(DOC))
        doc['goals'][0]['player_id'] = '9999'
        doc['goals'][0]['player_id_source'] = '365sports athleteId'
        out = self.run_it(doc=doc)
        self.assertEqual(out['goals'][0]['player_id'], '9999')
        self.assertEqual(out['goals'][0]['player_id_source'], '365sports athleteId')


if __name__ == '__main__':
    unittest.main()
