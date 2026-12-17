#!/usr/bin/env python3
"""The builder's own loop writes a disputed score on the row, and drives the real code rather than a copy.

2026-12-13 (parent): `score_conflict` was unit-tested at the function, and the branch that calls it had never
run - "a path that has never run is a path that fails the first time it matters". This test runs `main()` with a
canned 365 API, so the code under test is the code the cycle runs: the centre is a file, the search, results and
game endpoints are the three calls the loop makes, and the published document is read back.
"""
import datetime as dt
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
_spec = importlib.util.spec_from_file_location('build_match_events',
                                               os.path.join(ROOT, 'scripts', 'build_match_events.py'))
B = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(B)

# 2026-12-17 (parent 16:41 EET): the row was pinned to 2026-12-12T17:00Z, and `main()` reads candidates out of a
# `--hours-back 48` window. Five days later the row was outside it, so the loop built 0 rows and five tests failed on
# a loop that was working - a fixed date in a fixture is a timestamp in disguise. The kickoff is now three hours
# before the moment the test runs, which is inside the window on any day, and the key is built from it so the two
# cannot drift apart.
KICKOFF = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=3)).replace(minute=0, second=0, microsecond=0)
KICKOFF_ISO = KICKOFF.strftime('%Y-%m-%dT%H:%M:%SZ')
AS_OF_ISO = (KICKOFF + dt.timedelta(minutes=110)).strftime('%Y-%m-%dT%H:%M:%SZ')

CENTRE_ROW = {
    'match_key': KICKOFF.strftime('%Y-%m-%d|%H:%M') + '|ys:9888|ys:7943',
    'kickoff_utc': KICKOFF_ISO,
    'status': 'finished',
    'followed': True,
    'home_ar': 'ليتشي',
    'away_ar': 'ساسولو',
    'competition_ar': 'الدوري الإيطالي',
    'score_home': 0,
    'score_away': 2,
    'score': {'home': 0, 'away': 2, 'source': 'live-lane/365scores', 'as_of': AS_OF_ISO},
}


def api(results_score, game_score):
    """The three endpoints the loop calls, with the two scores set independently."""
    def call(path, **params):
        if path == '/web/search/':
            return {'competitors': [{'id': 111, 'name': 'ليتشي', 'sportId': 1},
                                    {'id': 222, 'name': 'ساسولو', 'sportId': 1}]}
        if path == '/web/games/results/':
            return {'games': [{'id': 999, 'startTime': KICKOFF.isoformat(),
                               'homeCompetitor': {'id': 111, 'name': 'ليتشي', 'score': str(results_score[0])},
                               'awayCompetitor': {'id': 222, 'name': 'ساسولو', 'score': str(results_score[1])},
                               'statusText': 'FT'}]}
        if path == '/web/game/':
            return {'game': {'homeCompetitor': {'id': 111, 'name': 'ليتشي', 'score': str(game_score[0])},
                             'awayCompetitor': {'id': 222, 'name': 'ساسولو', 'score': str(game_score[1])},
                             'statusText': 'FT', 'members': [], 'events': []}}
        return {}
    return call


class TheLoopRecordsTheConflict(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.centre = os.path.join(self.dir, 'centre.json')
        self.out = os.path.join(self.dir, 'events.json')
        self.existing = os.path.join(self.dir, 'existing.json')
        self.state = os.path.join(self.dir, 'state.json')
        self.corrections = os.path.join(self.dir, 'score_corrections.json')
        json.dump({'schema': 'score-corrections/1', 'note': '', 'corrections': [], 'verified': []},
                  open(self.corrections, 'w', encoding='utf-8'))
        with open(self.centre, 'w', encoding='utf-8') as fh:
            json.dump({'matches': [CENTRE_ROW]}, fh)
        json.dump({'schema': 1, 'matches': []}, open(self.existing, 'w', encoding='utf-8'))

    def _run(self, results_score, game_score):
        real = (B.call, B.latin_names, B.fixture_ids)
        B.call = api(results_score, game_score)
        B.latin_names = lambda: {}
        B.fixture_ids = lambda: {}
        try:
            B.main(['--center', self.centre, '--out', self.out, '--existing', self.existing,
                    '--state', self.state, '--cards-out', os.path.join(self.dir, 'cards.json'),
                    '--report', os.path.join(self.dir, 'report.json'),
                    '--corrections', self.corrections,
                    '--limit', '5', '--budget-seconds', '30', '--skip-fresh-minutes', '0'])
        finally:
            B.call, B.latin_names, B.fixture_ids = real
        return json.load(open(self.out, encoding='utf-8'))

    def test_a_game_endpoint_that_disagrees_with_the_results_endpoint_is_recorded(self):
        doc = self._run(results_score=(0, 2), game_score=(0, 1))
        rows = [r for r in doc.get('matches') or [] if r.get('match_key') == CENTRE_ROW['match_key']]
        self.assertEqual(len(rows), 1, 'the row must publish, not be refused')
        conflict = rows[0].get('score_conflict')
        self.assertIsNotNone(conflict, 'the disputed score must be on the row')
        self.assertEqual(conflict['ours'], [0, 2])
        self.assertEqual(conflict['theirs'], [0, 1])
        self.assertEqual(conflict['theirs_source'], '365 webws /web/games/results/')
        self.assertEqual(conflict['ours_source'], 'live-lane/365scores')

    def test_an_agreeing_game_publishes_without_a_conflict(self):
        doc = self._run(results_score=(0, 2), game_score=(0, 2))
        rows = [r for r in doc.get('matches') or [] if r.get('match_key') == CENTRE_ROW['match_key']]
        self.assertEqual(len(rows), 1)
        self.assertNotIn('score_conflict', rows[0])

    def test_the_conflict_is_written_where_the_centre_reads_it(self):
        # 2026-12-13 (parent): the conflict used to live only on match_events.json, which carries no score, so it
        # changed nothing the screen showed. The centre reads data/score_corrections.json and already writes
        # score_source_state `contradicted` from it, so the record has to land there.
        self._run(results_score=(0, 2), game_score=(0, 1))
        doc = json.load(open(self.corrections, encoding='utf-8'))
        recs = [r for r in doc.get('verified') or [] if r.get('match_key') == CENTRE_ROW['match_key']]
        self.assertEqual(len(recs), 1, 'the disputed score must reach the corrections file')
        rec = recs[0]
        self.assertEqual((rec['home'], rec['away']), (0, 1), 'the record carries what 365 said')
        self.assertIn('web/games/results', rec['source'])
        self.assertTrue(rec['source_url'].startswith('https://www.365scores.com/'))
        self.assertTrue(rec['read_at_utc'])

    def test_an_agreeing_score_writes_nothing(self):
        self._run(results_score=(0, 2), game_score=(0, 2))
        doc = json.load(open(self.corrections, encoding='utf-8'))
        self.assertEqual([r for r in doc.get('verified') or []
                          if r.get('match_key') == CENTRE_ROW['match_key']], [])

    def test_the_counters_record_no_refusal_for_the_conflict(self):
        doc = self._run(results_score=(0, 2), game_score=(0, 1))
        counts = doc.get('counts') or {}
        self.assertEqual(counts.get('built_this_run'), 1)
        self.assertEqual(counts.get('skipped'), 0)
        self.assertEqual(counts.get('skipped_reasons') or {}, {})


def api_two_games(score):
    """Two games inside the 90-minute window that both fit the fixture: the ambiguity the loop must record."""
    def call(path, **params):
        if path == '/web/search/':
            return {'competitors': [{'id': 111, 'name': 'ليتشي', 'sportId': 1},
                                    {'id': 222, 'name': 'ساسولو', 'sportId': 1}]}
        if path == '/web/games/results/':
            return {'games': [
                {'id': 901, 'startTime': KICKOFF.isoformat(),
                 'homeCompetitor': {'id': 111, 'name': 'ليتشي', 'score': str(score[0])},
                 'awayCompetitor': {'id': 222, 'name': 'ساسولو', 'score': str(score[1])},
                 'statusText': 'FT'},
                {'id': 902, 'startTime': (KICKOFF + dt.timedelta(minutes=20)).isoformat(),
                 'homeCompetitor': {'id': 111, 'name': 'ليتشي', 'score': str(score[0])},
                 'awayCompetitor': {'id': 222, 'name': 'ساسولو', 'score': str(score[1])},
                 'statusText': 'FT'}]}
        if path == '/web/game/':
            return {'game': {'homeCompetitor': {'id': 111, 'name': 'ليتشي', 'score': str(score[0])},
                             'awayCompetitor': {'id': 222, 'name': 'ساسولو', 'score': str(score[1])},
                             'statusText': 'FT', 'members': [], 'events': []}}
        return {}
    return call


class TwoGamesPinningOneFixtureAreRecorded(unittest.TestCase):
    """2026-12-13 (parent): this used to refuse the row. A recorded ambiguity beats a fixture with no events."""

    def test_the_row_publishes_and_says_two_games_fitted(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        centre = os.path.join(d, 'centre.json')
        json.dump({'matches': [CENTRE_ROW]}, open(centre, 'w', encoding='utf-8'))
        existing = os.path.join(d, 'existing.json')
        json.dump({'schema': 1, 'matches': []}, open(existing, 'w', encoding='utf-8'))
        out = os.path.join(d, 'events.json')
        real = (B.call, B.latin_names, B.fixture_ids)
        B.call, B.latin_names, B.fixture_ids = api_two_games((0, 2)), (lambda: {}), (lambda: {})
        try:
            B.main(['--center', centre, '--out', out, '--existing', existing,
                    '--state', os.path.join(d, 'state.json'), '--cards-out', os.path.join(d, 'cards.json'),
                    '--report', os.path.join(d, 'report.json'),
                    '--corrections', os.path.join(d, 'score_corrections.json'),
                    '--limit', '5', '--budget-seconds', '30', '--skip-fresh-minutes', '0'])
        finally:
            B.call, B.latin_names, B.fixture_ids = real
        doc = json.load(open(out, encoding='utf-8'))
        rows = [r for r in doc.get('matches') or [] if r.get('match_key') == CENTRE_ROW['match_key']]
        self.assertEqual(len(rows), 1, 'the row must publish')
        cand = rows[0].get('match_candidates') or {}
        self.assertTrue(cand.get('ambiguous_match'), 'two games fitted and the row must say so')
        self.assertEqual(cand.get('ambiguous_games'), ['901', '902'])
        self.assertGreaterEqual(cand.get('candidates_considered') or 0, 1)


if __name__ == '__main__':
    unittest.main()
