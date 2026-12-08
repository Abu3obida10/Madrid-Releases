"""The cap on goal rows is measured on the final score, not on the live read the correction replaces."""
import importlib.util
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))


def load():
    spec = importlib.util.spec_from_file_location(
        'bmc_cap', os.path.join(ROOT, 'scripts', 'build_match_center.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


BMC = load()

THREE_TWO = {'home': [{'player': 'أ', 'minute': 12, 'type': 'goal'},
                      {'player': 'ب', 'minute': 40, 'type': 'goal'},
                      {'player': 'ج', 'minute': 70, 'type': 'goal'}],
             'away': [{'player': 'د', 'minute': 20, 'type': 'goal'},
                      {'player': 'ه', 'minute': 55, 'type': 'goal'}]}


class FinaliseNoLongerCutsToTheScore(unittest.TestCase):
    def test_three_named_goals_survive_a_one_one_score(self):
        sc = {'home': [dict(e) for e in THREE_TWO['home']], 'away': [dict(e) for e in THREE_TWO['away']]}
        out = BMC.finalise_scorers(sc, label='x')
        assert len(out['home']) == 3 and len(out['away']) == 2

    def test_a_nameless_row_is_still_dropped(self):
        sc = {'home': [{'player': None, 'minute': 5, 'type': 'goal'},
                       {'player': 'أ', 'minute': 12, 'type': 'goal'}], 'away': []}
        out = BMC.finalise_scorers(sc, label='x')
        assert [e['player'] for e in out['home']] == ['أ']

    def test_the_same_goal_twice_is_still_one_goal(self):
        sc = {'home': [{'player': 'أ', 'minute': 12, 'type': 'goal'},
                       {'player': 'أ', 'minute': 12, 'type': 'goal'}], 'away': []}
        out = BMC.finalise_scorers(sc, label='x')
        assert len(out['home']) == 1


class TheCapRunsOnTheFinalScore(unittest.TestCase):
    def test_a_list_longer_than_the_score_is_cut_to_the_score(self):
        sc = {'home': [dict(e) for e in THREE_TWO['home']], 'away': [dict(e) for e in THREE_TWO['away']]}
        out = BMC.cap_scorers_to_score(sc, {'home': 2, 'away': 2}, label='x')
        assert len(out['home']) == 2 and len(out['away']) == 2

    def test_a_list_that_matches_the_score_is_left_alone(self):
        sc = {'home': [dict(e) for e in THREE_TWO['home']], 'away': [dict(e) for e in THREE_TWO['away']]}
        out = BMC.cap_scorers_to_score(sc, {'home': 3, 'away': 2}, label='x')
        assert len(out['home']) == 3 and len(out['away']) == 2

    def test_a_short_side_is_reported_and_never_filled(self):
        sc = {'home': [{'player': 'أ', 'minute': 12, 'type': 'goal'}], 'away': []}
        out = BMC.cap_scorers_to_score(sc, {'home': 3, 'away': 1}, label='x')
        assert len(out['home']) == 1 and out['away'] == []

    def test_no_score_means_no_cut(self):
        sc = {'home': [dict(e) for e in THREE_TWO['home']], 'away': []}
        out = BMC.cap_scorers_to_score(sc, None, label='x')
        assert len(out['home']) == 3


class TheOrderIsWhatLostTheGoals(unittest.TestCase):
    """The row that lost goals: a lane list of 3-2, a live read of 1-1, and the correction that says 3-2."""

    CORR = {'match_key': 'k', 'home': 3, 'away': 2,
            'superseded': {'home': 1, 'away': 1, 'source': 'live-lane/365scores'},
            'source_url': 'https://example.invalid/m', 'read_at_utc': '2026-12-08T06:43:00Z',
            'says': 'the page reads 3 - 2 on a finished match'}

    def row(self):
        rec = {'match_key': 'k', 'score': {'home': 1, 'away': 1, 'source': 'live-lane'}}
        BMC.apply_scorers(rec, {'scorers_state': 'parsed', 'scorers': [
            {'side': 'home', 'player_name_ar': 'أ', 'minute': 12, 'type': 'normal', 'state': 'single_source_ysscores'},
            {'side': 'home', 'player_name_ar': 'ب', 'minute': 40, 'type': 'normal', 'state': 'single_source_ysscores'},
            {'side': 'home', 'player_name_ar': 'ج', 'minute': 70, 'type': 'normal', 'state': 'single_source_ysscores'},
            {'side': 'away', 'player_name_ar': 'د', 'minute': 20, 'type': 'normal', 'state': 'single_source_ysscores'},
            {'side': 'away', 'player_name_ar': 'ه', 'minute': 55, 'type': 'normal', 'state': 'single_source_ysscores'},
        ]}, None)
        return rec

    def test_the_list_survives_the_old_live_read(self):
        rec = self.row()
        assert len(rec['scorers']['home']) == 3, 'the cap must not run before the score is corrected'

    def test_after_the_correction_the_three_goals_are_still_there(self):
        rec = self.row()
        BMC.apply_score_corrections(rec, self.CORR)
        rec['scorers'] = BMC.cap_scorers_to_score(rec['scorers'], rec.get('score'), label='k')
        assert len(rec['scorers']['home']) == 3 and len(rec['scorers']['away']) == 2
        assert rec['score']['home'] == 3 and rec['score']['away'] == 2
