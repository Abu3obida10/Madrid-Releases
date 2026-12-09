"""A disallowed goal stays in the centre with its type, and no goal count ever includes it.

Measured on the served files of 2026-12-09: match_scorers.json carries 39 goals typed `disallowed` on 428 match keys
the centre also publishes, and none of them reached the centre - `scorer_file_scorers()` skipped them with
`continue`. The card could not draw a cancelled goal because the row did not exist, not because the field was
missing. Keeping the row is only safe if every count that means "goals" skips it: a cancelled goal added to a count
inflates the number, and a count that decides how many rows to keep would drop a real goal to make room.
"""
import collections
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_match_center as C


class TheVocabulary(unittest.TestCase):
    def test_the_type_is_named_not_skipped(self):
        self.assertEqual(C.SCORER_TYPE.get('disallowed'), 'disallowed')

    def test_a_row_keeps_its_type_and_its_side(self):
        out = C.scorer_file_scorers({'scorers': [
            {'player_name_ar': 'أ', 'side': 'home', 'minute': 10, 'type': 'normal'},
            {'player_name_ar': 'ب', 'side': 'home', 'minute': 20, 'type': 'disallowed'},
            {'player_name_ar': 'ج', 'side': 'away', 'minute': 30, 'type': 'penalty'}]})
        self.assertEqual([e['type'] for e in out['home']], ['goal', 'disallowed'])
        self.assertEqual([e['type'] for e in out['away']], ['penalty_goal'])

    def test_counts_as_a_goal_skips_only_the_disallowed(self):
        self.assertFalse(C.counts_as_a_goal({'type': 'disallowed'}))
        for t in ('goal', 'penalty_goal', 'own_goal', None, ''):
            self.assertTrue(C.counts_as_a_goal({'type': t} if t is not None else {}))


class NoCountIncludesIt(unittest.TestCase):
    def sc(self):
        return {'home': [{'player': 'أ', 'minute': 10, 'type': 'goal'},
                         {'player': 'ب', 'minute': 20, 'type': 'disallowed'},
                         {'player': 'ج', 'minute': 30, 'type': 'goal'}],
                'away': [{'player': 'د', 'minute': 40, 'type': 'penalty_goal'}]}

    def test_the_cap_keeps_every_disallowed_row(self):
        out = C.cap_scorers_to_score(self.sc(), {'home': 2, 'away': 1}, label='t')
        self.assertEqual([e['type'] for e in out['home']], ['goal', 'disallowed', 'goal'])
        self.assertEqual(len(out['away']), 1)

    def test_the_cap_never_drops_a_goal_to_keep_a_disallowed_row(self):
        out = C.cap_scorers_to_score(self.sc(), {'home': 1, 'away': 1}, label='t')
        self.assertEqual([e['type'] for e in out['home']], ['goal', 'disallowed'])

    def test_the_named_count_is_goals_only(self):
        self.assertEqual(C.named_goal_count(self.sc()), 3)

    def test_the_row_name_count_is_goals_only(self):
        row = {'scorers': [{'player_name_ar': 'أ', 'type': 'normal'},
                           {'player_name_ar': 'ب', 'type': 'disallowed'}]}
        self.assertEqual(C.scorer_row_names(row), 1)


class OnThePublishedScorersFile(unittest.TestCase):
    """The whole file, not a sample: keeping the disallowed rows must never push a side above its score."""

    def setUp(self):
        path = os.path.join(ROOT, 'match_scorers.json')
        if not os.path.exists(path):
            self.skipTest('match_scorers.json is not in this checkout')
        with open(path, encoding='utf-8') as fh:
            self.rows = (json.load(fh) or {}).get('rows') or []

    def test_no_side_ends_up_with_more_goals_than_its_score(self):
        checked = over = kept_disallowed = 0
        for r in self.rows:
            fs = r.get('final_score')
            if not (isinstance(fs, list) and len(fs) == 2 and all(isinstance(x, int) for x in fs)):
                continue
            checked += 1
            sc = C.scorer_file_scorers(r)
            if not sc:
                continue
            kept_disallowed += sum(1 for side in ('home', 'away') for e in sc[side] if e['type'] == 'disallowed')
            out = C.cap_scorers_to_score(sc, {'home': fs[0], 'away': fs[1]}, label=str(r.get('match_key')))
            for side, n in (('home', fs[0]), ('away', fs[1])):
                goals = sum(1 for e in out[side] if C.counts_as_a_goal(e))
                if goals > n:
                    over += 1
        self.assertGreaterEqual(checked, 400, 'the file should carry at least 400 scored rows')
        self.assertEqual(over, 0, 'a side ended up with more goals than its score')
        self.assertGreater(kept_disallowed, 0, 'the disallowed rows must survive the cap')


if __name__ == '__main__':
    unittest.main()
