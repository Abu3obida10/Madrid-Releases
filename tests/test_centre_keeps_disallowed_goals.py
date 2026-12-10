"""A disallowed goal stays in the centre with its type, and no goal count ever includes it.

Measured on the served files of 2026-12-09: match_scorers.json carries 39 goals typed `disallowed` on 428 match keys
the centre also publishes, and none of them reached the centre - `scorer_file_scorers()` skipped them with
`continue`. The card could not draw a cancelled goal because the row did not exist, not because the field was
missing. Keeping the row is only safe if every count that means "goals" skips it: a cancelled goal added to a count
inflates the number, and a count that decides how many rows to keep would drop a real goal to make room.
"""
import collections
import datetime as dt
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_match_center as C

# The scorers lane runs every couple of hours, so a match that finished after its last build cannot be in the file
# yet. Three hours covers the widest gap measured on 2026-12-09 (06:17, 08:40, 10:36, 12:17, 14:30, 16:20, 18:11,
# 19:49, 21:47, 23:51Z).
GRACE_MINUTES = 180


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
        self.assertEqual(over, 0, 'a side ended up with more goals than its score')
        self.assertGreater(kept_disallowed, 0, 'the disallowed rows must survive the cap')

    @staticmethod
    def _instant(value):
        try:
            return dt.datetime.strptime(str(value), '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=dt.timezone.utc)
        except (TypeError, ValueError):
            return None

    def test_every_in_scope_finished_match_has_a_scorer_row(self):
        """The floor is coverage of his own 34, not a row count measured on a wider file.

        400 was calibrated on a file that carried 49 out-of-scope competitions. The
        scope fence deleted those rows, the count fell to 293, and every finished fixture inside the 34 was still
        covered. A row count that out-of-scope rows can pad is not a floor; this one cannot be padded, because a row
        for an out-of-scope competition cannot stand in for one he does.

        A match that finished after the scorers file was last built cannot be in it, so the window starts
        GRACE_MINUTES before that build - the lane runs every couple of hours, and that wait is not a defect.
        """
        centre_path = os.path.join(ROOT, 'match_center.json')
        if not os.path.exists(centre_path):
            self.skipTest('match_center.json is not in this checkout')
        with open(os.path.join(ROOT, 'data', 'competition_alias_table.json'), encoding='utf-8') as fh:
            table = json.load(fh) or {}
        shown = {(e.get('centre_string') or '').strip() for e in table.get('entries') or []
                 if e.get('render') == 'show'}
        shown |= {(n or '').strip() for n in table.get('followed') or []}
        fav = set()
        fav_path = os.path.join(ROOT, 'favorites_fixtures.json')
        if os.path.exists(fav_path):
            with open(fav_path, encoding='utf-8') as fh:
                fav = {str(v) for v in ((json.load(fh) or {}).get('team_ids') or {}).values() if v}
        with open(os.path.join(ROOT, 'match_scorers.json'), encoding='utf-8') as fh:
            scorers = json.load(fh) or {}
        with open(centre_path, encoding='utf-8') as fh:
            centre = json.load(fh) or {}
        built = self._instant(scorers.get('updated_at'))
        covered = set()
        for r in scorers.get('rows') or []:
            fs = r.get('final_score')
            if isinstance(fs, list) and len(fs) == 2 and all(isinstance(x, int) for x in fs):
                covered.add(r.get('match_key'))
        expected = []
        for m in centre.get('matches') or []:
            if (m.get('status') or '').lower() != 'finished':
                continue
            key = str(m.get('match_key') or '')
            in_scope = (m.get('competition_ar') or '').strip() in shown or bool(fav & set(key.split('|')))
            if not in_scope:
                continue
            kickoff = self._instant(m.get('kickoff_utc'))
            if built and kickoff and (built - kickoff).total_seconds() < GRACE_MINUTES * 60:
                continue
            expected.append(m)
        missing = [str(m.get('match_key')) for m in expected if m.get('match_key') not in covered]
        self.assertEqual(
            missing, [],
            'in-scope finished matches: %d · with a scorer row: %d · missing: %d · first missing key: %s'
            % (len(expected), len(expected) - len(missing), len(missing), (missing[0] if missing else '-')))
        self.assertGreaterEqual(
            len(covered), len(expected),
            'the file carries %d scored rows for %d finished matches in scope: an out-of-scope row cannot stand in'
            % (len(covered), len(expected)))


if __name__ == '__main__':
    unittest.main()
