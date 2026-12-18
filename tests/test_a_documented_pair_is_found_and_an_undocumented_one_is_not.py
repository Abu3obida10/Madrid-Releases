"""A documented pair is found; an undocumented one is still not.

Parent 2026-12-18 07:00 Cairo: two fixtures kept the events lane red for ten cycles because 365 spells the clubs
differently from this repo - «ريد ستار بلغراد» answers nothing and «النجم الأحمر» answers id 8957, and 365 calls
«إيجناتيا» «روغورجينة» (id 49773, nameForURL kf-egnatia). The pairs are documented in
data/club_aliases_365.json with the fixture that proves them, and `find_game` asks the documented spelling when the
row's own spelling finds nothing.

The rule the owner set is the second half of every test here: the threshold did not move. A name the table does not
document still has to clear 0.82 on its own letters, so a differently spelled club nobody has proved stays unmatched
rather than being matched to whatever the search happened to answer.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import build_match_events as B

KICK = '2026-12-17T20:00:00Z'
SEARCH = {
    'ريد ستار بلغراد': [],
    'النجم الأحمر': [{'id': 8957, 'name': 'النجم الأحمر', 'sportId': 1, 'nameForURL': 'fk-crvena-zvezda'}],
    'طرابزون سبور': [{'id': 950, 'name': 'طرابزون سبور', 'sportId': 1, 'nameForURL': 'trabzonspor'}],
    'إيجناتيا': [],
    'روغورجينة': [{'id': 49773, 'name': 'روغورجينة', 'sportId': 1, 'nameForURL': 'kf-egnatia'}],
    'سبورتينج براغا': [{'id': 4000, 'name': 'سبورتينج براغا', 'sportId': 1, 'nameForURL': 'sc-braga'}],
    'فريق مجهول': [],
    'نادي آخر تماما': [{'id': 7777, 'name': 'نادي آخر تماما', 'sportId': 1, 'nameForURL': 'another-club'}],
}
GAME_4828843 = {'id': 4828843, 'startTime': '2026-12-17T22:00:00+02:00', 'statusText': 'انتهت',
                'homeCompetitor': {'name': 'النجم الأحمر', 'score': '2'},
                'awayCompetitor': {'name': 'طرابزون سبور', 'score': '1'}}
GAME_4828835 = {'id': 4828835, 'startTime': '2026-12-17T22:00:00+02:00', 'statusText': 'انتهت',
                'homeCompetitor': {'name': 'سبورتينج براغا', 'score': '4'},
                'awayCompetitor': {'name': 'روغورجينة', 'score': '2'}}
GAME_WRONG = {'id': 9999999, 'startTime': '2026-12-17T22:00:00+02:00', 'statusText': 'انتهت',
              'homeCompetitor': {'name': 'نادي آخر تماما', 'score': '1'},
              'awayCompetitor': {'name': 'فريق ثالث', 'score': '0'}}
RESULTS = {8957: [GAME_4828843], 950: [GAME_4828843], 49773: [GAME_4828835], 4000: [GAME_4828835],
           7777: [GAME_WRONG]}


class DocumentedPairsAreFound(unittest.TestCase):
    def setUp(self):
        self._call, self._pins, self._sleep = B.call, B.fixture_ids, B.time.sleep

        def fake_call(path, **params):
            if path == '/web/search/':
                return {'competitors': SEARCH.get(params.get('query'), [])}
            return {'games': RESULTS.get(params.get('competitors'), [])}
        B.call = fake_call
        B.fixture_ids = lambda: {}
        B.time.sleep = lambda *_: None

    def tearDown(self):
        B.call, B.fixture_ids, B.time.sleep = self._call, self._pins, self._sleep

    def _match(self, key, home, away, sh, sa):
        return B.find_game({'match_key': key, 'home_ar': home, 'away_ar': away,
                            'competition_ar': 'دوري المؤتمر الأوروبي', 'kickoff_utc': KICK,
                            'score_home': sh, 'score_away': sa}, {})

    def test_a_club_365_spells_another_way_is_found_through_its_documented_pair(self):
        gid, _cid, ev = self._match('2026-12-17|20:00|ys:8687|ys:9752', 'ريد ستار بلغراد', 'طرابزون سبور', 2, 1)
        self.assertEqual(gid, 4828843, 'the documented pair «النجم الأحمر» is the same club at 1.0')
        self.assertTrue(ev.get('score_agrees'))

    def test_a_club_with_no_shared_letters_is_found_through_its_documented_pair(self):
        gid, _cid, ev = self._match('2026-12-17|20:00|ys:10264|ys:10039', 'سبورتينج براغا', 'إيجناتيا', 4, 2)
        self.assertEqual(gid, 4828835, '365 calls Egnatia «روغورجينة», and the pair is what says so')
        self.assertTrue(ev.get('score_agrees'))

    def test_an_undocumented_differently_spelled_club_is_still_not_matched(self):
        gid, _cid, ev = self._match('2026-12-18|22:00|ys:1|ys:2', 'فريق مجهول', 'فريق ثالث', 1, 0)
        self.assertIsNone(gid, 'a name the table does not document must not be matched by whatever the search answers')
        self.assertEqual(ev, 'no 365 game matched date+opponent')

    def test_the_threshold_did_not_move(self):
        # the two pairs share no letters worth 0.82: the pair is the evidence, not the letters
        self.assertLess(B.similar_team('ريد ستار بلغراد', 'النجم الأحمر'), 0.82)
        self.assertLess(B.similar_team('إيجناتيا', 'روغورجينة'), 0.82)


if __name__ == '__main__':
    unittest.main()
