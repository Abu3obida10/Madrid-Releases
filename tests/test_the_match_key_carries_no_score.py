"""The pin is read from the field the file writes, and the score decides nothing on the way in.

Two defects, one function each, measured on the served file at 2026-12-13T17:23Z: four rows were refused with
`no 365 game matched date+score+opponent` (لاتسيو-روما، ليتشي-ساسولو، باريس-نادي باريس، دورتموند-أوغسبورغ) and all
four were already pinned in `data/fixture_365_ids.json`, under `game_365_id` - a field the reader never looked at,
because it asked for `game_id`. 778 pins were dead.

The second is the circularity the score gate created: the matcher needed the score to find the game, and the game
is what would correct the score. A row whose score disagreed was dropped, so `score_conflict` could never be
produced - the row never reached the comparison. The score is now evidence, and a tie-breaker between two games at
the same kickoff, never a condition for entry.

These cases run `find_game` itself with the network replaced, so a test that passes proves the function behaves,
not that a sentence is still in the file.
"""
import importlib.util
import pathlib
import sys
import unittest

HERE = pathlib.Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
SCRIPT = SCRIPTS / "build_match_events.py"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))


def _feed():
    spec = importlib.util.spec_from_file_location("build_match_events", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


MATCH = {'match_key': '2026-12-12|17:00|ys:9888|ys:7943', 'home_ar': 'ليتشي', 'away_ar': 'ساسولو',
         'competition_ar': 'الدوري الإيطالي', 'kickoff_utc': '2026-12-12T17:00:00Z',
         'score_home': 0, 'score_away': 2}


def _game(gid, home, away, score, start='2026-12-12T19:00:00+02:00', status=''):
    return {'id': gid, 'startTime': start, 'statusText': status,
            'homeCompetitor': {'id': 1, 'name': home, 'score': score[0]},
            'awayCompetitor': {'id': 2, 'name': away, 'score': score[1]}}


class ThePinIsReadFromTheFieldTheFileWrites(unittest.TestCase):
    def test_a_pin_under_game_365_id_is_used(self):
        f = _feed()
        f.F365_CACHE.clear()
        f.http_json = lambda url: {'fixtures': {'2026-12-12|17:00|ys:9888|ys:7943': {'game_365_id': 4732594}}}
        f.call = lambda *a, **k: self.fail('a pinned fixture must not be searched for')
        gid, _cid, ev = f.find_game(MATCH, {})
        self.assertEqual(gid, 4732594)
        self.assertEqual(ev['via'], 'data/fixture_365_ids.json')

    def test_a_pin_under_the_old_name_still_works(self):
        f = _feed()
        f.F365_CACHE.clear()
        f.http_json = lambda url: {'fixtures': {'2026-12-12|17:00|ys:9888|ys:7943': {'game_id': 99}}}
        f.call = lambda *a, **k: self.fail('a pinned fixture must not be searched for')
        self.assertEqual(f.find_game(MATCH, {})[0], 99)

    def test_an_entry_with_no_id_is_not_a_pin(self):
        f = _feed()
        f.F365_CACHE.clear()
        f.http_json = lambda url: {'fixtures': {'2026-12-12|17:00|ys:9888|ys:7943': {'state': 'not_found'}}}
        self.assertEqual(f.fixture_ids(), {})


class TheScoreIsComparedNotRequired(unittest.TestCase):
    def _search(self, games):
        f = _feed()
        f.F365_CACHE.clear()
        f.fixture_ids = lambda: {}
        f.latin_names = lambda: {}
        f.http_json = lambda url: {'fixtures': {}}

        def call(path, **params):
            if path == '/web/search/':
                return {'competitors': [{'id': 246, 'name': params.get('query'), 'sportId': 1}]}
            return {'games': games}
        f.call = call
        return f

    def test_a_game_whose_score_disagrees_is_matched_and_says_so(self):
        f = self._search([_game(11, 'ليتشي', 'ساسولو', (3, 1))])
        gid, _cid, ev = f.find_game(MATCH, {})
        self.assertEqual(gid, 11, 'the score is not a condition for entry')
        self.assertIs(ev['score_agrees'], False)
        self.assertEqual(ev['score'], (3, 1))

    def test_a_game_whose_score_agrees_says_that_too(self):
        f = self._search([_game(12, 'ليتشي', 'ساسولو', (0, 2))])
        gid, _cid, ev = f.find_game(MATCH, {})
        self.assertEqual(gid, 12)
        self.assertIs(ev['score_agrees'], True)

    def test_a_row_with_no_centre_score_is_matched_not_refused(self):
        f = self._search([_game(13, 'ليتشي', 'ساسولو', (2, 2))])
        no_score = dict(MATCH, score_home=None, score_away=None)
        gid, _cid, ev = f.find_game(no_score, {})
        self.assertEqual(gid, 13)
        self.assertIsNone(ev['score_agrees'], 'nothing to compare is not a disagreement')

    def test_two_games_at_one_kickoff_are_split_by_the_score(self):
        f = self._search([_game(14, 'ليتشي', 'ساسولو', (9, 9)), _game(15, 'ليتشي', 'ساسولو', (0, 2))])
        gid, _cid, ev = f.find_game(MATCH, {})
        self.assertEqual(gid, 15, 'the agreeing game wins the tie')
        self.assertIs(ev['score_agrees'], True)

    def test_two_games_that_both_agree_publish_and_record_the_ambiguity(self):
        f = self._search([_game(16, 'ليتشي', 'ساسولو', (0, 2)), _game(17, 'ليتشي', 'ساسولو', (0, 2))])
        gid, _cid, ev = f.find_game(MATCH, {})
        self.assertIn(gid, (16, 17), 'a recorded ambiguity beats a fixture with no events')
        self.assertIs(ev['ambiguous_match'], True)
        self.assertEqual(ev['ambiguous_games'], ['16', '17'])

    def test_the_refusal_no_longer_claims_the_score_was_the_key(self):
        f = self._search([])
        gid, _cid, reason = f.find_game(MATCH, {})
        self.assertIsNone(gid)
        self.assertNotIn('score', reason)


if __name__ == '__main__':
    unittest.main()
