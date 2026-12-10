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
        # 2026-12-09: the lane now also commits the team blocks it rebuilds once a day (parent 12:26), so the
        # guard's list carries them. 2026-12-10: it also commits data/crosswalk_gaps.json, the gap report the same
        # run writes, in the same position the workflow stages it. The assertion is unchanged in what it protects:
        # the commit names every file the lane writes, and the list is updated in the commit that changes the line
        # rather than after it - a guard edited on its own stops being a guard.
        self.assertIn('git add lineups lineups_index.json team_blocks team_blocks_index.json '
                      'data/match_venue_ref.json data/fotmob_page_h2h.json data/crosswalk_gaps.json '
                      'expected_lineups.json state.json', s)
        self.assertIn('guard_expected_lineups.py', s)
        self.assertIn('git checkout -q -- expected_lineups.json', s)
        keep = [ln for ln in s.splitlines() if ln.strip().startswith('KEEP=')][0]
        self.assertNotIn('expected_lineups', keep)


if __name__ == '__main__':
    unittest.main()


def named(key, kick, home, away, xi=True, source=None):
    f = fx(key, kick, xi)
    f['home_name_ar'], f['away_name_ar'] = home, away
    if source:
        f['home']['source'] = source
    return f


class GuardClasses(unittest.TestCase):
    K = '2026-12-08T20:00:00+00:00'

    def test_an_old_key_for_a_match_the_build_carries_under_a_ys_key_is_not_a_loss(self):
        pub = doc(named('manchester-united|rb-leipzig', self.K, 'A', 'B'), named('ys:1|ys:2', self.K, 'A', 'B'))
        built = doc(named('ys:1|ys:2', self.K, 'A', 'B'))
        self.assertTrue(G.judge(built, pub, NOW)[0])

    def test_the_old_key_is_still_a_loss_when_the_build_has_no_such_match(self):
        pub = doc(named('old|key', self.K, 'A', 'B'))
        built = doc(named('ys:1|ys:2', self.K, 'C', 'D'))
        ok, why = G.judge(built, pub, NOW)
        self.assertFalse(ok)
        self.assertTrue(any('lost_from_source' in w and 'old|key' in w for w in why))

    def test_the_same_names_at_another_kickoff_is_not_the_same_match(self):
        pub = doc(named('old|key', self.K, 'A', 'B'))
        built = doc(named('ys:1|ys:2', '2026-12-09T20:00:00+00:00', 'A', 'B'))
        self.assertFalse(G.judge(built, pub, NOW)[0])

    def test_an_xi_from_a_source_the_build_never_produced_is_not_compared(self):
        pub = doc(named('x|y', self.K, 'A', 'B', source='sofascore'), named('k', self.K, 'C', 'D', source='365scores'))
        built = doc(named('x|y', self.K, 'A', 'B', xi=False), named('k', self.K, 'C', 'D', source='365scores'))
        self.assertTrue(G.judge(built, pub, NOW)[0])

    def test_an_xi_lost_from_a_source_the_build_did_read_is_a_loss(self):
        pub = doc(named('x', self.K, 'A', 'B', source='365scores'), named('k', self.K, 'C', 'D', source='365scores'))
        built = doc(named('x', self.K, 'A', 'B', xi=False), named('k', self.K, 'C', 'D', source='365scores'))
        ok, why = G.judge(built, pub, NOW)
        self.assertFalse(ok)
        self.assertTrue(any('lost_from_source: x ' in w for w in why))

    def test_the_count_and_the_rows_are_over_the_same_set(self):
        pub = doc(named('old', self.K, 'A', 'B'), named('ys:1', self.K, 'A', 'B'), named('ys:3', self.K, 'E', 'F'))
        built = doc(named('ys:1', self.K, 'A', 'B'), named('ys:3', self.K, 'E', 'F'))
        self.assertTrue(G.judge(built, pub, NOW)[0])

    def test_a_spelling_difference_in_the_club_name_is_still_the_same_match(self):
        pub = doc(named('slug|key', self.K, 'A', '\u0644\u0627\u064a\u0628\u0632\u062c'))
        built = doc(named('ys:1|ys:2', self.K, 'A', '\u0644\u0627\u064a\u0628\u0632\u064a\u062c'))
        self.assertTrue(G.judge(built, pub, NOW)[0])

    def test_a_different_club_at_the_same_kickoff_is_not_the_same_match(self):
        pub = doc(named('slug|key', self.K, 'Arsenal', 'Real Madrid'))
        built = doc(named('ys:1|ys:2', self.K, 'Chelsea', 'Barcelona'))
        self.assertFalse(G.judge(built, pub, NOW)[0])

    def test_the_same_source_page_at_the_same_kickoff_is_the_same_match_under_any_names(self):
        pub = doc(named('slug|key', self.K, 'Man United', 'Leipzig'))
        built = doc(named('ys:1|ys:2', self.K, 'Manchester United', 'RB Leipzig'))
        pub['fixtures'][0]['home']['source_url'] = 'https://src/game/?c=21&gameId=1'
        built['fixtures'][0]['home']['source_url'] = 'https://src/game/?gameId=1&c=63'
        self.assertTrue(G.judge(built, pub, NOW)[0])
