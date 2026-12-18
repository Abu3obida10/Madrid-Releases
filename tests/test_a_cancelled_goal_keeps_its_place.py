"""A cancelled goal keeps its place and its type; a list that does not add up says so on the row.

Owner 2026-12-18 (parent 02:15 Cairo): "لما السكور يتصلّح لـ1-1، قايمة الأهداف ماتفضلش 3 أهداف من غير تفسير. الهدف 83'
(ياسين العياري) لازم يتحمل نوعه الحقيقي - «ملغي» - ويترسم ملغي على الشاشة، مش يتشال فيسكت الصف ... وصف فيه سكور وأهداف
مش متسقة من غير علامة = عدّاد بيفشل."

The row this was measured on: 2026-12-17|20:00|ys:10200|ys:10204 (باناثينيكوس × برايتون). The centre published 1-2 with
three goals; the source's own page reads 1-1 on a finished match, and live_ticks carries `goal_disallowed` at 85'
(`reason_ar: Var`, `reason_label: الهدف الغي`) for the 83' goal. The event was in the tick and the scorer list never
used it, so the third goal looked like a goal that counted.
"""
import importlib.util
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, 'scripts', path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


C = load('bmc_goals', 'build_match_center.py')
G = load('guard_goals', 'guard_no_unmarked_goal_mismatch.py')

KEY = '2026-12-17|20:00|ys:10200|ys:10204'


def tick_with_the_cancellation():
    """The events live_ticks.json carried for this fixture, cut to the ones that matter here."""
    return {'status': 'FT', 'events': [
        {'type': 'goal', 'minute': 32, 'team': 'away', 'player': 'تشارالامبوس كوستولاس'},
        {'type': 'goal', 'minute': 62, 'team': 'home', 'player': 'فاكوندو بيليستري'},
        {'type': 'goal', 'minute': 83, 'team': 'away', 'player': 'ياسين العياري'},
        {'type': 'goal_disallowed', 'minute': 85, 'team': 'away', 'player': None, 'reason_ar': 'Var',
         'reason_label': 'الهدف الغي', 'sub_type_id': 25, 'sources': ['365'],
         'first_seen_utc': '2026-12-17T21:57:39.000Z'}]}


def row(score=(1, 2)):
    return {'match_key': KEY,
            'score': {'home': score[0], 'away': score[1], 'source': 'live-lane/365scores',
                      'as_of': '2026-12-17T23:01:15Z'},
            'scorers': {'home': [{'player': 'فاكوندو بيليستري', 'minute': 62, 'type': 'goal'}],
                        'away': [{'player': 'تشارالامبوس كوستولاس', 'minute': 32, 'type': 'goal'},
                                 {'player': 'ياسين العياري', 'minute': 83, 'type': 'goal'}]}}


class ACancelledGoalKeepsItsPlace(unittest.TestCase):
    def test_the_83rd_minute_goal_is_typed_disallowed_and_stays_in_the_list(self):
        rec = row()
        self.assertEqual(C.type_the_cancelled_goals(rec, tick_with_the_cancellation()), 1)
        away = rec['scorers']['away']
        self.assertEqual(len(away), 2, 'the goal is not removed')
        self.assertEqual(away[1]['minute'], 83)
        self.assertEqual(away[1]['type'], 'disallowed')
        basis = away[1]['disallowed_basis']
        self.assertEqual(basis['event'], 'goal_disallowed')
        self.assertEqual((basis['goal_minute'], basis['event_minute']), (83, 85))
        self.assertEqual(basis['reason_ar'], 'Var')
        self.assertEqual(basis['seen_at'], '2026-12-17T21:57:39.000Z')

    def test_a_cancelled_goal_does_not_count_towards_the_score(self):
        rec = row(score=(1, 1))
        C.type_the_cancelled_goals(rec, tick_with_the_cancellation())
        self.assertEqual(C.counting_goals_of(rec), {'home': 1, 'away': 1})
        self.assertFalse(C.counts_as_a_goal(rec['scorers']['away'][1]))

    def test_a_cancellation_with_no_goal_in_the_list_is_recorded_not_invented(self):
        rec = row()
        rec['scorers']['away'] = [{'player': 'تشارالامبوس كوستولاس', 'minute': 32, 'type': 'goal'}]
        self.assertEqual(C.type_the_cancelled_goals(rec, tick_with_the_cancellation()), 0)
        self.assertEqual(len(rec['scorers']['away']), 1, 'no goal row is invented')
        self.assertEqual(rec['goals_cancelled_without_a_goal'][0]['event_minute'] if 'event_minute'
                         in rec['goals_cancelled_without_a_goal'][0] else
                         rec['goals_cancelled_without_a_goal'][0]['minute'], 85)

    def test_a_goal_already_typed_is_not_retyped(self):
        rec = row()
        rec['scorers']['away'][1]['type'] = 'disallowed'
        self.assertEqual(C.type_the_cancelled_goals(rec, tick_with_the_cancellation()), 0)

    def test_a_tick_with_no_cancellation_changes_nothing(self):
        rec = row()
        self.assertEqual(C.type_the_cancelled_goals(rec, {'events': [{'type': 'goal', 'minute': 10}]}), 0)
        self.assertEqual(rec['scorers']['away'][1]['type'], 'goal')


class ALabelIsNotAName(unittest.TestCase):
    """365 writes its event word where a player's name belongs: name "الهدف الغي", nameForURL "y.-ayari"."""

    def test_the_label_is_recognised(self):
        for label in ('الهدف الغي', 'هدف ملغي', 'ملغى', 'VAR', 'goal', 'هدف', 'penalty'):
            self.assertTrue(C.is_a_label_not_a_name(label), label)

    def test_a_real_name_is_not_a_label(self):
        for name in ('ياسين العياري', 'فاكوندو بيليستري', 'Y. Ayari', '', None):
            self.assertFalse(C.is_a_label_not_a_name(name), name)

    def test_a_tick_goal_named_with_the_label_publishes_no_name(self):
        tick = {'events': [{'type': 'goal', 'minute': 83, 'team': 'away', 'player_name': 'الهدف الغي'}]}
        out = C.tick_scorers(tick)
        self.assertIsNone(out['away'][0]['player'], 'the label never reaches the card as a scorer')
        self.assertEqual(out['away'][0]['minute'], 83)

    def test_a_label_on_any_source_list_is_refused_before_the_card(self):
        sc = {'home': [{'player': 'الهدف الغي', 'minute': 12, 'type': 'goal'}],
              'away': [{'player': 'تشارالامبوس كوستولاس', 'minute': 32, 'type': 'goal'}]}
        C.finalise_scorers(sc, label=KEY)
        self.assertEqual([e['player'] for e in sc['home']], [], 'the label row is not printed as a scorer')
        self.assertEqual([e['player'] for e in sc['away']], ['تشارالامبوس كوستولاس'])

    def test_a_cancellation_that_arrives_only_in_vars_still_types_the_goal(self):
        rec = row()
        tick = {'events': [], 'vars': [{'seq': 16, 'minute': 85, 'team': 'away', 'label': 'الهدف الغي',
                                        'reason_ar': 'Var', 'sub_type_id': 25, 'player_id': 67617930}]}
        self.assertEqual(C.type_the_cancelled_goals(rec, tick), 1)
        self.assertEqual(rec['scorers']['away'][1]['type'], 'disallowed')


class AListThatDoesNotAddUpSaysSo(unittest.TestCase):
    def test_a_short_list_is_marked_with_both_numbers(self):
        rec = row(score=(1, 1))          # 83' still counted as a goal, so the list reads 1-2 against 1-1
        C.mark_the_goal_lists_that_do_not_add_up([rec])
        mark = rec['goals_mismatch']
        self.assertEqual(mark['score'], [1, 1])
        self.assertEqual(mark['counting_goals'], [1, 2])
        self.assertEqual(mark['short_by'], [0, -1])

    def test_a_list_that_adds_up_carries_no_mark(self):
        rec = row(score=(1, 1))
        C.type_the_cancelled_goals(rec, tick_with_the_cancellation())
        C.mark_the_goal_lists_that_do_not_add_up([rec])
        self.assertNotIn('goals_mismatch', rec)

    def test_a_stale_mark_is_removed_when_the_numbers_agree(self):
        rec = row(score=(1, 1))
        rec['goals_mismatch'] = {'score': [1, 2], 'counting_goals': [1, 1]}
        C.type_the_cancelled_goals(rec, tick_with_the_cancellation())
        C.mark_the_goal_lists_that_do_not_add_up([rec])
        self.assertNotIn('goals_mismatch', rec)

    def test_a_row_with_no_goals_is_not_marked(self):
        rec = {'match_key': KEY, 'score': {'home': 1, 'away': 1}, 'scorers': {'home': [], 'away': []}}
        C.mark_the_goal_lists_that_do_not_add_up([rec])
        self.assertNotIn('goals_mismatch', rec)


class TheGuardFailsOnAnUnmarkedMismatch(unittest.TestCase):
    def _run(self, doc):
        fd, path = tempfile.mkstemp(suffix='.json')
        with os.fdopen(fd, 'w', encoding='utf-8') as fh:
            json.dump(doc, fh)
        try:
            return G.main([path])
        finally:
            os.unlink(path)

    def test_an_unmarked_mismatch_fails(self):
        self.assertEqual(self._run({'matches': [row(score=(1, 1))]}), 1)

    def test_a_marked_mismatch_passes(self):
        rec = row(score=(1, 1))
        C.mark_the_goal_lists_that_do_not_add_up([rec])
        self.assertEqual(self._run({'matches': [rec]}), 0)

    def test_a_list_that_adds_up_passes(self):
        rec = row(score=(1, 1))
        C.type_the_cancelled_goals(rec, tick_with_the_cancellation())
        self.assertEqual(self._run({'matches': [rec]}), 0)

    def test_a_file_that_cannot_be_read_is_not_a_pass(self):
        self.assertEqual(G.main([os.path.join(ROOT, 'no-such-file.json')]), 1)


if __name__ == '__main__':
    unittest.main()
