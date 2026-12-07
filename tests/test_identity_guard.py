"""A consumer that names a fixture the centre carries must use the centre's key.

Owner 2026-12-07: the served files disagreed about the same fixture, and every disagreement looked like a data
gap. identity_guard.py resolves a consumer key three ways - exact, retired, and by fixture identity - and fails
when the third resolves to a centre row: that is a key no reader can join on.
"""
import os
import sys
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import identity_guard as G  # noqa: E402
import match_identity as M  # noqa: E402


def centre_row(key, home, away):
    return {'match_key': key, 'date': key[:10], 'home_ar': home, 'away_ar': away,
            'kickoff_utc': key[:10] + 'T' + key[11:16] + ':00Z'}


class DetectsAForeignKey(unittest.TestCase):
    def test_a_consumer_key_that_names_a_centre_fixture_differently_is_flagged(self):
        centre = [centre_row(M.match_key('2026-12-04', '12:30', 'masar', 'mega-sport'), 'مسار', 'ميجا سبورت')]
        consumers = {'match_stats.json': [{'match_key': '2026-12-04|12:30|ys:1786755|ys:2097026',
                                           'kickoff_utc': '2026-12-04T12:30:00Z',
                                           'home': 'مسار', 'away': 'ميجا سبورت'}]}
        result = G.check(centre=centre, consumers=consumers)
        self.assertEqual([(f['file'], f['key']) for f in result['foreign']],
                         [('match_stats.json', '2026-12-04|12:30|ys:1786755|ys:2097026')])

    def test_the_centre_key_itself_is_not_flagged(self):
        key = M.match_key('2026-12-04', '12:30', 'masar', 'mega-sport')
        centre = [centre_row(key, 'مسار', 'ميجا سبورت')]
        consumers = {'match_stats.json': [{'match_key': key, 'kickoff_utc': '2026-12-04T12:30:00Z',
                                           'home': 'مسار', 'away': 'ميجا سبورت'}]}
        self.assertEqual(G.check(centre=centre, consumers=consumers)['foreign'], [])

    def test_a_fixture_the_centre_does_not_carry_is_scope_not_a_foreign_key(self):
        centre = [centre_row(M.match_key('2026-12-04', '12:30', 'masar', 'mega-sport'), 'مسار', 'ميجا سبورت')]
        consumers = {'match_stats.json': [{'match_key': '2026-12-09|12:30|ys:1|ys:2',
                                           'kickoff_utc': '2026-12-09T12:30:00Z',
                                           'home': 'أحد', 'away': 'آخر'}]}
        result = G.check(centre=centre, consumers=consumers)
        self.assertEqual(result['foreign'], [])
        self.assertEqual(result['files']['match_stats.json']['outside_centre'], 1)


class TodayFiles(unittest.TestCase):
    """The published files: nothing beyond the recorded centre key-shape cases."""

    def test_no_new_foreign_key_and_no_stale_baseline_entry(self):
        result = G.check()
        found = {(f['file'], f['key']): f['centre_key'] for f in result['foreign']}
        self.assertEqual(sorted(set(found) - set(G.KNOWN_FOREIGN)), [],
                         'a consumer names a centre fixture under a key the centre does not carry')
        self.assertEqual(sorted(set(G.KNOWN_FOREIGN) - set(found)), [],
                         'a recorded case is no longer foreign: prune KNOWN_FOREIGN')

    def test_most_fixtures_resolve_without_a_legacy_key(self):
        result = G.check()
        for name in ('match_channels.json', 'match_stats.json', 'favorites_fixtures.json'):
            c = result['files'].get(name)
            if not c:
                continue
            self.assertGreater(c['exact'], 0, name)
            self.assertLessEqual(c['via_legacy'], 60, '%s leans on legacy keys too much' % name)


if __name__ == '__main__':
    unittest.main()
