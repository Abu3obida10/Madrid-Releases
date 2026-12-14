"""A needs_review hold is re-run against the evidence, and cleared only when both halves of the comparison agree.

Owner 2026-12-14 (parent 09:28 and 09:30 Cairo). Measured that morning: 24 rows carried a hold, one of them dated
2026-12-09 for a 3-3 fixture whose centre list read 2-3 while 365 read 3-3 at 5', 42', 71' / 53', 62', 79'. The mark
outlived its evidence and no job walked the queue, so every hold is re-compared here on the lists this build holds.

The rule, tested below one clause at a time:
  - cleared only when the per-side counts equal the centre score AND the two lists agree goal for goal (minute and
    side); a count that agrees with a list that does not stays held;
  - a held row writes both lists in its reason, `centre [...] vs 365 [...]`, so a person reads the disagreement;
  - a row whose centre carries no goals at all is published as one source and every entry says
    `single_source_365scores`;
  - clearing writes `review_cleared_at` and `review_cleared_evidence`, and a second run does not re-clear or re-date.
"""
import importlib.util
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))


def load():
    spec = importlib.util.spec_from_file_location(
        'bms_hold', os.path.join(ROOT, 'scripts', 'build_match_scorers.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


M = load()
NOW = '2026-12-14T07:30:00Z'


def g(minute, side, name='لاعب'):
    return {'minute': minute, 'side': side, 'player_name_ar': name, 'type': 'normal'}


def centre(key, home, away):
    return {'matches': [{'match_key': key,
                         'scorers': {'home': [{'player': n, 'minute': m, 'type': 'goal'} for m, n in home],
                                     'away': [{'player': n, 'minute': m, 'type': 'goal'} for m, n in away]}}]}


def row(key, score, goals):
    return {'match_key': key, 'final_score': list(score), 'scorers_state': 'needs_review',
            'scorers': [], 'scorers_365': [dict(x) for x in goals]}


class AHoldIsAComparison(unittest.TestCase):
    def test_both_lists_agree_so_the_hold_clears_with_the_centre_list(self):
        k = '2026-12-08|20:00|ys:1|ys:2'
        doc = {'rows': [row(k, (3, 3), [g(5, 'home'), g(42, 'home'), g(71, 'home'),
                                        g(53, 'away'), g(62, 'away'), g(79, 'away')])]}
        out = M.reevaluate_holds(doc, centre(k, [(5, 'أ'), (42, 'ب'), (71, 'ج')],
                                                [(53, 'د'), (62, 'هـ'), (79, 'و')]), NOW)
        r = doc['rows'][0]
        self.assertEqual(out['cleared'], 1)
        self.assertEqual(out['cleared_with_centre_list'], 1)
        self.assertEqual(out['cleared_365_only'], 0)
        self.assertEqual(r['scorers_state'], 'parsed')
        self.assertEqual(r['scorers_source'], 'match_center+365scores')
        self.assertEqual(r['review_cleared_at'], NOW)
        self.assertTrue(r['review_cleared_evidence'])
        self.assertEqual(len(r['scorers']), 6)

    def test_counts_agree_but_the_lists_do_not_so_it_stays_held_and_names_both(self):
        k = '2026-12-09|19:00|ys:3|ys:4'
        doc = {'rows': [row(k, (1, 1), [g(12, 'home'), g(55, 'away')])]}
        out = M.reevaluate_holds(doc, centre(k, [(12, 'أ')], [(70, 'ب')]), NOW)
        r = doc['rows'][0]
        self.assertEqual(out['cleared'], 0)
        self.assertEqual(out['still_held'], 1)
        self.assertEqual(r['scorers_state'], 'needs_review')
        self.assertNotIn('review_cleared_at', r)
        self.assertEqual(r['scorers'], [])
        self.assertIn('centre [12 h, 70 a]', r['note'])
        self.assertIn('vs 365 [12 h, 55 a]', r['note'])
        self.assertEqual(r['review_rechecked_at'], NOW)

    def test_the_centre_has_no_list_so_the_365_list_publishes_as_one_source(self):
        k = '2026-12-12|13:00|ys:5|ys:6'
        doc = {'rows': [row(k, (2, 1), [g(5, 'home'), g(18, 'home'), g(51, 'away')])]}
        out = M.reevaluate_holds(doc, centre(k, [], []), NOW)
        r = doc['rows'][0]
        self.assertEqual(out['cleared'], 1)
        self.assertEqual(out['cleared_365_only'], 1)
        self.assertEqual(out['cleared_with_centre_list'], 0)
        self.assertEqual(r['scorers_state'], 'parsed')
        self.assertEqual(r['scorers_source'], '365scores')
        self.assertEqual([x['state'] for x in r['scorers']], ['single_source_365scores'] * 3)
        self.assertIn('no goal list', r['review_cleared_evidence'])

    def test_a_365_list_that_does_not_add_up_to_the_score_stays_held(self):
        k = '2026-12-10|20:00|ys:7|ys:8'
        doc = {'rows': [row(k, (3, 0), [g(5, 'home'), g(18, 'home')])]}
        out = M.reevaluate_holds(doc, centre(k, [], []), NOW)
        r = doc['rows'][0]
        self.assertEqual(out['cleared'], 0)
        self.assertEqual(r['scorers_state'], 'needs_review')
        self.assertNotIn('review_cleared_at', r)

    def test_no_365_list_at_all_is_not_a_clear(self):
        k = '2026-12-11|20:00|ys:9|ys:10'
        doc = {'rows': [row(k, (0, 0), [])]}
        out = M.reevaluate_holds(doc, centre(k, [], []), NOW)
        self.assertEqual(out['cleared'], 0)
        self.assertEqual(doc['rows'][0]['scorers_state'], 'needs_review')

    def test_a_hold_with_no_365_list_says_the_comparison_could_not_run(self):
        k = '2026-12-07|15:00|ys:11|ys:12'
        doc = {'rows': [row(k, (2, 2), [])]}
        out = M.reevaluate_holds(doc, centre(k, [(20, 'أ'), (60, 'ب')], [(75, 'ج'), (88, 'د')]), NOW)
        r = doc['rows'][0]
        self.assertEqual(out['still_held'], 1)
        self.assertEqual(out['still_held_without_365_list'], 1)
        self.assertIn('no 365 list is stored', r['note'])
        self.assertIn('centre [20 h, 60 h, 75 a, 88 a]', r['note'])
        self.assertEqual(r['scorers_state'], 'needs_review')

    def test_a_cleared_row_is_not_re_cleared_or_re_dated(self):
        k = '2026-12-08|20:00|ys:1|ys:2'
        doc = {'rows': [row(k, (1, 0), [g(5, 'home')])]}
        c = centre(k, [], [])
        M.reevaluate_holds(doc, c, '2026-12-14T07:00:00Z')
        self.assertEqual(doc['rows'][0]['review_cleared_at'], '2026-12-14T07:00:00Z')
        out = M.reevaluate_holds(doc, c, NOW)
        self.assertEqual(out['cleared'], 0)
        self.assertEqual(doc['rows'][0]['review_cleared_at'], '2026-12-14T07:00:00Z')

    def test_rows_that_are_not_held_are_left_alone(self):
        doc = {'rows': [{'match_key': 'x', 'final_score': [1, 1], 'scorers_state': 'parsed', 'scorers': [g(9, 'home')]}]}
        before = [dict(r) for r in doc['rows']]
        out = M.reevaluate_holds(doc, {'matches': []}, NOW)
        self.assertEqual(out, {'cleared': 0, 'still_held': 0, 'cleared_with_centre_list': 0,
                               'cleared_365_only': 0, 'still_held_without_365_list': 0})
        self.assertEqual(doc['rows'], before)


if __name__ == '__main__':
    unittest.main(verbosity=2)
