"""One file per match, under 40 KB, so a 1 GB television can open a match screen.

Owner 2026-12-15 02:00 Cairo: `match_events.json` is 6.8 MB and the device reads one match at a time. The limit is
40 KB per file, and a match over it keeps its timeline and its lineup and moves its momentum to `momentum/<name>.json`
because momentum is the last thing the screen needs.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import publish_match_shards as S  # noqa: E402


def event(minute=10, side='home', type_='goal'):
    return {'type': type_, 'minute': minute, 'team': side, 'player_ar': 'لاعب',
            'source_urls': [{'url': 'https://www.365scores.com/ar/football/match/1'}]}


def events_row(key='2026-12-10|18:00|ys:101752|ys:101745', momentum=None):
    return {'match_key': key, 'competition_ar': 'الدوري المصري', 'home_name_ar': 'غزل المحلة',
            'away_name_ar': 'الأهلي المصري', 'kickoff_utc': '2026-12-10T18:00:00Z', 'final_score': [1, 2],
            'events': [event(11), event(69), event(33, 'away', 'disallowed_goal')],
            'momentum': momentum}


def lineup_fixture(key='2026-12-10|18:00|ys:101752|ys:101745'):
    return {'match_key': key, 'state': 'both', 'checked_at': '2026-12-10T17:00:00Z', 'reason_ar': None,
            'home': {'formation': '4-2-3-1', 'starters': [{'name_ar': 'لاعب', 'ranking': 7.1}], 'bench': []},
            'away': {'formation': '3-4-2-1', 'starters': [{'name_ar': 'لاعب تاني', 'ranking': None}], 'bench': []}}


class TheFileName(unittest.TestCase):
    def test_a_match_key_becomes_a_name_a_filesystem_and_a_url_take(self):
        self.assertEqual(S.key_to_name('2026-12-10|18:00|ys:101752|ys:101745'),
                         '2026_12_10_18_00_ys_101752_ys_101745.json')

    def test_the_name_is_the_same_shape_the_lineups_tree_already_uses(self):
        # lineups/ files are 2026_11_29_01_30_ys_867280_ys_1427963.json - every separator is an underscore, so a
        # reader that already knows one tree knows the other
        self.assertEqual(S.key_to_name('2026-11-29|01:30|ys:867280|ys:1427963'),
                         '2026_11_29_01_30_ys_867280_ys_1427963.json')


class OneFilePerMatch(unittest.TestCase):
    def build(self, rows, fixtures, max_bytes=S.MAX_BYTES):
        S.MAX_BYTES = max_bytes
        return S.build({'matches': rows}, {'fixtures': fixtures})

    def test_the_timeline_and_the_lineup_land_in_one_file(self):
        out = self.build([events_row()], [lineup_fixture()])
        self.assertEqual(len(out), 1)
        doc = list(out.values())[0][0]
        self.assertEqual(doc['schema'], 'match-shard/1')
        self.assertEqual(len(doc['events']), 3)
        self.assertEqual(doc['lineups']['home']['starters'][0]['ranking'], 7.1)
        self.assertIsNone(doc['lineups']['away']['starters'][0]['ranking'])

    def test_the_page_is_named_once_instead_of_on_every_event(self):
        doc = list(self.build([events_row()], []).values())[0][0]
        self.assertEqual(doc['source_url'], 'https://www.365scores.com/ar/football/match/1')
        self.assertTrue(all('source_urls' not in e for e in doc['events']))

    def test_a_match_with_only_a_lineup_still_gets_a_file(self):
        out = self.build([], [lineup_fixture()])
        self.assertEqual(len(out), 1)
        doc = list(out.values())[0][0]
        self.assertEqual(doc['events'], [])
        self.assertIsNotNone(doc['lineups'])

    def test_a_match_with_neither_is_not_written(self):
        self.assertEqual(self.build([], [{'match_key': 'k'}]), {})

    def test_no_shot_chart_says_so_instead_of_carrying_an_empty_object(self):
        doc = list(self.build([events_row()], []).values())[0][0]
        self.assertEqual(doc['momentum']['state'], 'not_in_source')

    def test_a_file_over_the_limit_moves_its_momentum_out(self):
        big = {'shots': [{'minute': i, 'side': 'home', 'xg': 0.1} for i in range(400)], 'series': []}
        out = self.build([events_row(momentum=big)], [lineup_fixture()], max_bytes=2000)
        doc, mom = list(out.values())[0]
        self.assertEqual(doc['momentum']['state'], 'published_separately')
        self.assertEqual(doc['momentum']['file'], 'momentum/2026_12_10_18_00_ys_101752_ys_101745.json')
        self.assertEqual(len(mom['momentum']['shots']), 400)

    def test_a_file_inside_the_limit_keeps_its_momentum(self):
        mom = {'shots': [{'minute': 4, 'side': 'away', 'xg': 0.03}], 'series': []}
        doc, split = list(self.build([events_row(momentum=mom)], [], max_bytes=10 ** 6).values())[0]
        self.assertIsNone(split)
        self.assertEqual(doc['momentum']['shots'][0]['minute'], 4)


class WritingTheShards(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.ev = os.path.join(self.dir, 'match_events')
        self.mo = os.path.join(self.dir, 'momentum')

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_a_stale_momentum_file_is_removed_when_the_match_no_longer_needs_one(self):
        os.makedirs(self.mo)
        name = 'k.json'
        open(os.path.join(self.mo, name), 'w').write('{"old":1}')
        S.write({name: ({'match_key': 'k', 'events': []}, None)}, self.ev, self.mo)
        self.assertFalse(os.path.exists(os.path.join(self.mo, name)))
        self.assertTrue(os.path.exists(os.path.join(self.ev, name)))

    def test_what_is_written_is_json_a_reader_can_open(self):
        S.write({'k.json': ({'match_key': 'k', 'events': [], 'source_url': None}, None)}, self.ev, self.mo)
        self.assertEqual(json.load(open(os.path.join(self.ev, 'k.json')))['match_key'], 'k')


if __name__ == '__main__':
    unittest.main()
