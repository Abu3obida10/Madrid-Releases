"""A consumer that names a fixture the centre carries must use the centre's key.

Owner 2026-12-07: the served files disagreed about the same fixture, and every disagreement looked like a data
gap. identity_guard.py resolves a consumer key three ways - exact, retired, and by fixture identity - and fails
when the third resolves to a centre row: that is a key no reader can join on.

Owner 2026-12-09 (parent): the class that read the published files is gone from this suite. A test that reads what
was published is red or green by the clock and by whichever lane ran last, not by the code - TodayFiles was the
third of that shape in one day, after ServedSourceHealth and the news ticker's. The published shape is answered by
scripts/identity_guard.py, which runs in guards.yml over the same files and prints the numbers; the two ceilings it
did not carry (via_legacy, and a consumer carrying rows with no exact key) moved into it with the date they were
measured. What stays in this file builds its own fixtures.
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


class TheRecordedCeilings(unittest.TestCase):
    """The numbers the deleted published-files class asserted, answered against a result this test builds."""

    @staticmethod
    def result(**files):
        return {'files': files, 'foreign': []}

    def test_a_consumer_inside_the_ceiling_is_not_a_breach(self):
        r = self.result(**{'match_stats.json': {'rows': 443, 'exact': 443, 'via_legacy': 60,
                                                'outside_centre': 0}})
        self.assertEqual(G.ceiling_breaches(r), [])

    def test_a_consumer_past_the_ceiling_is_named_with_its_number(self):
        r = self.result(**{'match_channels.json': {'rows': 1065, 'exact': 1004, 'via_legacy': 61,
                                                   'outside_centre': 0}})
        self.assertEqual(G.ceiling_breaches(r), [('match_channels.json', 61, 1065)])

    def test_a_consumer_with_rows_and_not_one_exact_key_is_flagged(self):
        r = self.result(**{'match_stats.json': {'rows': 5, 'exact': 0, 'via_legacy': 0, 'outside_centre': 0},
                           'match_channels.json': {'rows': 5, 'exact': 1, 'via_legacy': 0, 'outside_centre': 0}})
        self.assertEqual(G.no_exact_join(r), ['match_stats.json'])

    def test_a_consumer_with_no_rows_is_not_flagged(self):
        r = self.result(**{'match_stats.json': {'rows': 0, 'exact': 0, 'via_legacy': 0, 'outside_centre': 0}})
        self.assertEqual(G.no_exact_join(r), [])


if __name__ == '__main__':
    unittest.main()
