"""The state a goal and a goal list were obtained by reaches the centre, instead of being dropped there."""
import importlib.util
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))


def load():
    spec = importlib.util.spec_from_file_location(
        'bmc', os.path.join(ROOT, 'scripts', 'build_match_center.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


BMC = load()


class TheGoalKeepsItsState(unittest.TestCase):
    def test_a_goal_from_the_scorers_file_keeps_its_state(self):
        row = {'scorers_state': 'parsed', 'scorers': [
            {'side': 'home', 'player_name_ar': 'أحمد', 'minute': 12, 'type': 'normal',
             'state': 'two_source_agree'}]}
        out = BMC.scorer_file_scorers(row)
        assert out['home'][0]['state'] == 'two_source_agree'
        assert out['home'][0]['type'] == 'goal'

    def test_a_goal_with_no_state_gets_none_invented(self):
        row = {'scorers': [{'side': 'away', 'player_name_ar': 'سامي', 'minute': 3, 'type': 'penalty'}]}
        out = BMC.scorer_file_scorers(row)
        assert 'state' not in out['away'][0]

    def test_a_tick_goal_says_it_came_from_the_tick(self):
        tick = {'events': [{'type': 'goal', 'team': 'home', 'player_name': 'كريم', 'minute': 9}]}
        out = BMC.tick_scorers(tick)
        assert out['home'][0]['state'] == 'live_ticks_365'

    def test_a_disallowed_goal_is_published_with_its_type(self):
        # the rule is inverted: a cancelled goal used to be dropped here, so the card could not draw one at all.
        # It stays now, typed, and every count that means "goals" skips it (see counts_as_a_goal).
        row = {'scorers': [{'side': 'home', 'player_name_ar': 'x', 'minute': 5, 'type': 'disallowed'}]}
        out = BMC.scorer_file_scorers(row)
        assert out is not None
        assert [e['type'] for e in out['home']] == ['disallowed']
        assert BMC.named_goal_count(out) == 0


class TheRowKeepsItsScorersState(unittest.TestCase):
    def test_the_lane_state_reaches_the_row(self):
        rec = {'match_key': 'k', 'score': {'home': 1, 'away': 0}}
        sc_row = {'scorers_state': 'parsed', 'scorers': [
            {'side': 'home', 'player_name_ar': 'أحمد', 'minute': 12, 'type': 'normal',
             'state': 'two_source_agree'}]}
        BMC.apply_scorers(rec, sc_row, None)
        assert rec['scorers_state'] == 'parsed'

    def test_a_row_the_lane_never_wrote_gets_no_invented_state(self):
        rec = {'match_key': 'k', 'score': {'home': 1, 'away': 0}}
        BMC.apply_scorers(rec, None, {'events': [{'type': 'goal', 'team': 'home',
                                                  'player_name': 'كريم', 'minute': 9}]})
        assert 'scorers_state' not in rec
        assert rec['scorers']['home'][0]['state'] == 'live_ticks_365'


class ACarriedGoalSaysWhereItCameFrom(unittest.TestCase):
    """A goal no lane names this run is still on the card, because the previous row is the base of every row."""

    def test_a_carried_goal_is_labelled_by_its_source(self):
        rec = {'match_key': 'k', 'score': {'home': 1, 'away': 0},
               'scorers': {'home': [{'player': 'أحمد', 'minute': 12, 'type': 'goal', 'photo': None}],
                           'away': []}}
        BMC.apply_scorers(rec, None, None)
        assert rec['scorers']['home'][0]['state'] == 'carried_from_previous_centre'

    def test_a_carried_goal_keeps_the_type_it_already_had(self):
        rec = {'match_key': 'k', 'score': {'home': 1, 'away': 0},
               'scorers': {'home': [{'player': 'أحمد', 'minute': 12, 'type': 'penalty_goal', 'photo': None}],
                           'away': []}}
        BMC.apply_scorers(rec, None, None)
        assert rec['scorers']['home'][0]['type'] == 'penalty_goal'

    def test_a_carried_goal_that_already_has_a_state_keeps_it(self):
        rec = {'match_key': 'k', 'score': {'home': 1, 'away': 0},
               'scorers': {'home': [{'player': 'أحمد', 'minute': 12, 'type': 'goal',
                                     'state': 'single_source_ysscores'}], 'away': []}}
        BMC.apply_scorers(rec, None, None)
        assert rec['scorers']['home'][0]['state'] == 'single_source_ysscores'

    def test_a_goal_named_this_run_is_not_labelled_carried(self):
        rec = {'match_key': 'k', 'score': {'home': 1, 'away': 0},
               'scorers': {'home': [{'player': 'قديم', 'minute': 5, 'type': 'goal'}], 'away': []}}
        sc_row = {'scorers_state': 'parsed', 'scorers': [
            {'side': 'home', 'player_name_ar': 'جديد', 'minute': 30, 'type': 'normal',
             'state': 'two_source_agree'}]}
        BMC.apply_scorers(rec, sc_row, None)
        states = [e.get('state') for e in rec['scorers']['home']]
        assert states == ['two_source_agree']

    def test_the_previous_row_is_not_mutated_in_place(self):
        old_list = [{'player': 'أحمد', 'minute': 12, 'type': 'goal'}]
        rec = {'match_key': 'k', 'score': {'home': 1, 'away': 0}, 'scorers': {'home': old_list, 'away': []}}
        BMC.apply_scorers(rec, None, None)
        assert 'state' not in old_list[0]
