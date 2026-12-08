"""A build of expected_lineups.json replaces the published file only when it carries at least as many XIs in the window."""
import os
import sys
import unittest
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import guard_expected_lineups as G  # noqa: E402

NOW = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)


def fx(key, kick, xi=True):
    side = {'starters': [{'name': 'a'}]} if xi else {'starters': []}
    return {'match_key': key, 'kickoff_utc': kick, 'home': dict(side), 'away': {'starters': []}}


def doc(*f):
    return {'fixtures': list(f)}


class Guard(unittest.TestCase):
    def test_an_empty_build_over_a_good_file_is_refused(self):
        ok, why = G.judge(doc(fx('a', '2026-12-08T17:45:00+00:00', False)), doc(fx('a', '2026-12-08T17:45:00+00:00')), NOW)
        self.assertFalse(ok)
        self.assertTrue(why)

    def test_a_thinner_build_is_refused(self):
        pub = doc(fx('a', '2026-12-08T17:45:00+00:00'), fx('b', '2026-12-08T18:00:00+00:00'))
        built = doc(fx('a', '2026-12-08T17:45:00+00:00'))
        self.assertFalse(G.judge(built, pub, NOW)[0])

    def test_an_equal_or_fuller_build_passes(self):
        pub = doc(fx('a', '2026-12-08T17:45:00+00:00'))
        built = doc(fx('a', '2026-12-08T17:45:00+00:00'), fx('b', '2026-12-09T17:45:00+00:00'))
        self.assertTrue(G.judge(built, pub, NOW)[0])

    def test_a_published_fixture_that_rolled_out_is_exempt(self):
        pub = doc(fx('old', '2026-12-07T12:15:00+00:00'), fx('a', '2026-12-08T17:45:00+00:00'))
        built = doc(fx('a', '2026-12-08T17:45:00+00:00'))
        self.assertTrue(G.judge(built, pub, NOW)[0])

    def test_a_fixture_that_lost_its_xi_is_refused_even_if_the_total_holds(self):
        pub = doc(fx('a', '2026-12-08T17:45:00+00:00'))
        built = doc(fx('a', '2026-12-08T17:45:00+00:00', False), fx('b', '2026-12-08T19:00:00+00:00'))
        self.assertFalse(G.judge(built, pub, NOW)[0])

    def test_nothing_published_yet_passes(self):
        self.assertTrue(G.judge(doc(fx('a', '2026-12-08T17:45:00+00:00')), {}, NOW)[0])


class Workflow(unittest.TestCase):
    def test_the_commit_names_the_file_and_a_refusal_keeps_the_published_one(self):
        s = open(os.path.join(ROOT, '.github', 'workflows', 'refresh-lineups.yml'), encoding='utf-8').read()
        self.assertIn('git add lineups lineups_index.json lineups_*.json data/match_venue_ref.json '
                      'data/fotmob_page_h2h.json expected_lineups.json state.json', s)
        self.assertIn('guard_expected_lineups.py', s)
        self.assertIn('git checkout -q -- expected_lineups.json', s)
        keep = [ln for ln in s.splitlines() if ln.strip().startswith('KEEP=')][0]
        self.assertNotIn('expected_lineups', keep)


if __name__ == '__main__':
    unittest.main()
