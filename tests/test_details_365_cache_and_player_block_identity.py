#!/usr/bin/env python3
"""A cached 365 reply for a match that has not finished is a snapshot, and a game for another match is refused.

Three failures shared one sentence: a read that failed, a game that names other clubs, a match that has not
finished and a finished match with no per-player numbers all published "the game states no per-player numbers".
The cache made the first one permanent, because a reply written before kickoff was reused on every later build.
These pin the four states apart, the identity check on the game, and the rule that only a finished game is final.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import build_match_details_feed as feed  # noqa: E402

HOME_AR, AWAY_AR = 'غزل المحلة', 'الأهلي'


def reply(home=HOME_AR, away=AWAY_AR, status_group='4', status_text='انتهت', stats=True,
          start='2026-12-10T20:00:00+02:00'):
    members = []
    for i in range(1, 3):
        member = {'id': i}
        if stats:
            member['stats'] = [{'type': 30, 'value': 90}, {'type': 27, 'value': 1}]
        members.append(member)
    return {'game': {
        'id': 1, 'statusGroup': status_group, 'statusText': status_text, 'startTime': start,
        'members': [{'id': 1, 'name': 'لاعب أول', 'jerseyNumber': 9},
                    {'id': 2, 'name': 'لاعب تاني', 'jerseyNumber': 10}],
        'homeCompetitor': {'name': home, 'lineups': {'members': members}},
        'awayCompetitor': {'name': away, 'lineups': {'members': members}},
    }}


class TestFinal(unittest.TestCase):
    def test_a_finished_game_is_final(self):
        self.assertTrue(feed.game_365_is_final(reply()))

    def test_a_game_that_has_not_started_is_not_final(self):
        self.assertFalse(feed.game_365_is_final(reply(status_group='2', status_text='لم تبدأ')))
        self.assertFalse(feed.game_365_is_final(reply(status_group='3', status_text='جارية')))

    def test_an_error_reply_is_not_final(self):
        self.assertFalse(feed.game_365_is_final({'error': 'HTTPError: 429'}))
        self.assertFalse(feed.game_365_is_final(None))


class TestVerdict(unittest.TestCase):
    def test_a_matching_finished_game_gives_rows(self):
        block, why = feed.player_stats_verdict(reply(), 1, HOME_AR, AWAY_AR, '2026-12-10T18:00:00Z')
        self.assertIsNone(why)
        self.assertEqual(2, len(block['home']['rows']))
        self.assertEqual('لاعب أول', block['home']['rows'][0]['name_ar'])

    def test_a_failed_read_says_read_failed(self):
        block, why = feed.player_stats_verdict({'error': 'URLError: timed out'}, 1, HOME_AR, AWAY_AR)
        self.assertIsNone(block)
        self.assertTrue(why.startswith('read_failed (365'), why)

    def test_a_game_for_another_match_is_refused(self):
        block, why = feed.player_stats_verdict(reply(home='ريال مدريد', away='برشلونة'), 1, HOME_AR, AWAY_AR,
                                               '2026-12-10T18:00:00Z')
        self.assertIsNone(block)
        self.assertIn('not this fixture', why)

    def test_another_match_is_refused_even_when_it_carries_numbers(self):
        block, why = feed.player_stats_verdict(reply(home='ريال مدريد', away='برشلونة', stats=True), 1,
                                               HOME_AR, AWAY_AR, None)
        self.assertIsNone(block)
        self.assertIn('not this fixture', why)

    def test_one_side_matching_at_the_rows_kickoff_names_the_same_fixture(self):
        block, why = feed.player_stats_verdict(reply(away='الأهلي المصري'), 1, HOME_AR, AWAY_AR,
                                               '2026-12-10T18:00:00Z')
        self.assertIsNone(why, why)
        self.assertTrue(block)

    def test_a_match_that_has_not_finished_says_so(self):
        block, why = feed.player_stats_verdict(reply(status_group='2', status_text='لم تبدأ', stats=False), 1,
                                               HOME_AR, AWAY_AR, '2026-12-10T18:00:00Z')
        self.assertIsNone(block)
        self.assertTrue(why.startswith('not_played_yet'), why)
        self.assertIn('لم تبدأ', why)

    def test_a_finished_match_with_no_numbers_says_that(self):
        block, why = feed.player_stats_verdict(reply(stats=False), 1, HOME_AR, AWAY_AR, '2026-12-10T18:00:00Z')
        self.assertIsNone(block)
        self.assertIn('finished and states no per-player numbers', why)

    def test_the_four_reasons_are_four_different_sentences(self):
        reasons = [
            feed.player_stats_verdict({'error': 'x'}, 1, HOME_AR, AWAY_AR)[1],
            feed.player_stats_verdict(reply(home='أ', away='ب'), 1, HOME_AR, AWAY_AR, None)[1],
            feed.player_stats_verdict(reply(status_group='2', stats=False), 1, HOME_AR, AWAY_AR)[1],
            feed.player_stats_verdict(reply(stats=False), 1, HOME_AR, AWAY_AR)[1],
        ]
        self.assertEqual(4, len(set(reasons)), reasons)


class TestCacheIsFinalOnlyWhenFinished(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self._root, self._cache_dir = feed.ROOT, feed.G365_CACHE
        feed.ROOT, feed.G365_CACHE = self.tmp, '.365_cache'
        self.path = os.path.join(self.tmp, '.365_cache', 'game_7.json')
        os.makedirs(os.path.dirname(self.path), exist_ok=True)

    def tearDown(self):
        feed.ROOT, feed.G365_CACHE = self._root, self._cache_dir

    def _cache(self, doc):
        with open(self.path, 'w', encoding='utf-8') as f:
            json.dump(doc, f, ensure_ascii=False)

    def test_a_finished_cached_game_is_served_without_a_read(self):
        self._cache(reply())
        calls = []
        feed_urllib = feed.urllib.request.urlopen
        feed.urllib.request.urlopen = lambda *a, **k: calls.append(1)
        try:
            out = feed.game_365(7)
        finally:
            feed.urllib.request.urlopen = feed_urllib
        self.assertEqual([], calls)
        self.assertEqual(HOME_AR, out['game']['homeCompetitor']['name'])

    def test_a_cached_game_that_has_not_finished_is_read_again(self):
        self._cache(reply(status_group='2', status_text='لم تبدأ', stats=False))
        calls = []

        class _Resp:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self):
                return json.dumps(reply()).encode('utf-8')

        feed_urllib = feed.urllib.request.urlopen
        feed.urllib.request.urlopen = lambda *a, **k: (calls.append(1), _Resp())[1]
        try:
            out = feed.game_365(7)
        finally:
            feed.urllib.request.urlopen = feed_urllib
        self.assertEqual(1, len(calls))
        self.assertEqual('4', out['game']['statusGroup'])
        with open(self.path, encoding='utf-8') as f:
            self.assertEqual('4', json.load(f)['game']['statusGroup'])


if __name__ == '__main__':
    unittest.main()
