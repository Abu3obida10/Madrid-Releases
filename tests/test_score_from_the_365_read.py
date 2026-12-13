"""A score the document cannot prove is read from the 365 game the document names, before it is refused.

Owner 2026-12-13 (parent): 703 of 1,426 served documents published `score: null`, and 243 of them recorded a 365
game id. The guard was right to refuse an unprovable score; it was wrong to refuse without asking the source the
document itself names. `verified_at` is the moment of the read, never the moment of the build.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_match_details_feed as f  # noqa: E402

DOC = {'match_key': 'k',
       'first_read': {'reads': [{'source': '365scores game endpoint', 'id': 4828859,
                                 'source_url': 'https://webws.365scores.com/web/game/?gameId=4828859'}]},
       'score': {'home': 0, 'away': 1, 'source': '365scores'}}
CENTRE = {'match_key': 'k', 'score_home': None, 'score_away': None, 'score_source_state': 'unverified'}


def fake_game(home, away, read_at='2026-12-13T10:00:00Z'):
    return {'game': {'homeCompetitor': {'score': home}, 'awayCompetitor': {'score': away}},
            '_read_at_utc': read_at}


class ScoreReadTest(unittest.TestCase):
    def run_it(self, reply, centre=None, doc=None):
        import copy
        d = copy.deepcopy(doc or DOC)
        orig = f.game_365
        f.game_365 = lambda gid, refresh=False: reply
        try:
            verdict = f.drop_an_unverified_score(d, centre or CENTRE)
        finally:
            f.game_365 = orig
        return verdict, d

    def test_the_365_read_fills_the_score_and_names_its_moment(self):
        verdict, d = self.run_it(fake_game(2, 0))
        self.assertEqual(verdict, 'filled')
        self.assertEqual((d['score']['home'], d['score']['away']), (2, 0))
        self.assertEqual(d['score']['verified_at'], '2026-12-13T10:00:00Z')
        self.assertIn('4828859', d['score']['verified_url'])
        self.assertNotIn('score', d.get('absent') or {})

    def test_a_365_read_that_answers_nothing_leaves_the_reason(self):
        verdict, d = self.run_it({'error': 'URLError: timeout'})
        self.assertEqual(verdict, 'dropped')
        self.assertNotIn('score', d)
        self.assertEqual((d.get('absent') or {}).get('score_state'), 'unverified_after_read')

    def test_a_365_score_that_disagrees_with_the_centre_is_recorded_and_the_365_one_published(self):
        verdict, d = self.run_it(fake_game(2, 0), centre={'match_key': 'k', 'score_home': 0, 'score_away': 1,
                                                          'score_source_state': 'unverified'})
        self.assertEqual(verdict, 'filled')
        self.assertEqual((d['score']['home'], d['score']['away']), (2, 0))
        c = d.get('conflicts') or []
        self.assertEqual(len(c), 1)
        self.assertEqual(c[0]['field'], 'score')
        self.assertEqual(c[0]['chosen'], '365scores game endpoint')

    def test_a_document_with_no_365_read_keeps_the_old_refusal(self):
        verdict, d = self.run_it(fake_game(2, 0), doc={'match_key': 'k', 'score': {'home': 0, 'away': 1},
                                                       'first_read': {'reads': []}})
        self.assertEqual(verdict, 'dropped')
        self.assertNotIn('score_state', d.get('absent') or {})


if __name__ == '__main__':
    unittest.main()
