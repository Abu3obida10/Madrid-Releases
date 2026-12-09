"""A pinned pair resolves a fixture the site's search cannot, and never overrules the site.

Owner 2026-12-08 (parent 13:35Z): five fixtures in his followed competitions were refused because a club name has
several candidates on ysscores («النصر» is Al-Nassr in Saudi Arabia, Kuwait and Jordan). The pair is what decides,
the evidence is the centre's own row for the same fixture, and the key is the pair of names only - a pin that carries
a date fixes one match and lets the same two clubs be refused the next time they meet.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import forward_walk as W


class SilentSite:
    """The site binds nothing for either name: this is the 429-and-ambiguous case the pin exists for."""

    reads = 0

    def search(self, name):
        return []

    def team_rows(self, tid):
        return []

    def team_title(self, tid):
        return None

    def match_competition(self, mid):
        return None


class AgreeingSite:
    """The site binds both names to one verified pair, with ids the caller chooses."""

    def __init__(self, home_id, away_id, home, away, competition):
        self.home_id, self.away_id, self.home, self.away, self.competition = home_id, away_id, home, away, competition

    def search(self, name):
        if W.norm(name) == W.norm(self.home):
            return [dict(id=self.home_id, title=self.home, short=self.home, full=self.home)]
        if W.norm(name) == W.norm(self.away):
            return [dict(id=self.away_id, title=self.away, short=self.away, full=self.away)]
        return []

    def team_rows(self, tid):
        return [dict(home_id=self.home_id, away_id=self.away_id, home=self.home, away=self.away, match_id='m1')]

    def team_title(self, tid):
        return self.home if tid == self.home_id else self.away

    def match_competition(self, mid):
        return dict(title_ar=self.competition)


def cand(date='2026-12-08', home='الغرافة', away='النصر', comp='دوري أبطال آسيا للنخبة',
         kickoff='2026-12-08T16:00:00Z'):
    return W.Candidate(date=date, home_ar=home, away_ar=away, competition_ar=comp,
                       kickoff_utc=kickoff, kickoff_state='corroborated', source=dict(feed='kickoff_map'))


class ThePinResolvesWhatTheSearchCannot(unittest.TestCase):

    def test_the_pinned_pair_is_used_when_the_site_binds_nothing(self):
        row, reason = W.resolve_fixture(SilentSite(), cand())
        self.assertIsNone(reason)
        self.assertIsNotNone(row, reason)
        self.assertEqual((row['home_team_id'], row['away_team_id']), ('101897', '101918'))

    def test_the_pin_is_written_as_a_pin_with_no_votes(self):
        row, _ = W.resolve_fixture(SilentSite(), cand())
        res = row['source']['resolution']
        self.assertEqual(res['source'], 'pinned')
        self.assertEqual(res['votes'], 0)
        self.assertIn('centre_match_key', res)

    def test_the_key_is_the_pair_of_names_so_the_next_meeting_is_pinned_too(self):
        # a different day, a different competition, the same two clubs: still resolved, no second entry needed
        row, reason = W.resolve_fixture(SilentSite(), cand(date='2027-02-14', comp='دوري أبطال آسيا للنخبة',
                                                          kickoff='2027-02-14T16:00:00Z'))
        self.assertIsNotNone(row, reason)
        self.assertTrue(row['match_key'].startswith('2027-02-14'))
        self.assertEqual((row['home_team_id'], row['away_team_id']), ('101897', '101918'))

    def test_a_pair_that_is_not_pinned_is_still_refused(self):
        row, reason = W.resolve_fixture(SilentSite(), cand(home='الغرافة', away='الهلال'))
        self.assertIsNone(row)
        self.assertIn('no match row on the site', reason)

    def test_a_pinned_pair_with_no_kickoff_is_keyed_with_the_NA_state(self):
        # Owner 2026-12-09 (parent): a pinned pair with no time is still a fixture the served files carry. The row
        # is written with the shape and the three fields the 14 published NA rows use, instead of being declined.
        row, reason = W.resolve_fixture(SilentSite(), cand(kickoff=None))
        self.assertIsNone(reason)
        self.assertIsNotNone(row, reason)
        self.assertEqual(row['match_key'], '2026-12-08|NA|ys:101897|ys:101918')
        self.assertIsNone(row['kickoff_utc'])
        self.assertTrue(row['kickoff_time_unknown'])
        self.assertEqual(row['kickoff_state'], 'not_announced')
        self.assertTrue(str(row['kickoff_reason_ar']).strip())


class TheSiteWinsAndTheDisagreementIsRecorded(unittest.TestCase):

    def test_a_verified_resolution_beats_the_pin_and_records_it(self):
        site = AgreeingSite('999001', '999002', 'الغرافة', 'النصر', 'دوري أبطال آسيا للنخبة')
        row, reason = W.resolve_fixture(site, cand())
        self.assertIsNotNone(row, reason)
        self.assertEqual((row['home_team_id'], row['away_team_id']), ('999001', '999002'))
        res = row['source']['resolution']
        self.assertEqual(res['home'], 'search')
        self.assertIn('pinned_disagrees', res)
        self.assertEqual(res['pinned_disagrees']['pinned'], ['101897', '101918'])
        self.assertEqual(res['pinned_disagrees']['resolved'], ['999001', '999002'])

    def test_a_verified_resolution_that_agrees_with_the_pin_records_no_conflict(self):
        site = AgreeingSite('101897', '101918', 'الغرافة', 'النصر', 'دوري أبطال آسيا للنخبة')
        row, reason = W.resolve_fixture(site, cand())
        self.assertIsNotNone(row, reason)
        self.assertNotIn('pinned_disagrees', row['source']['resolution'])


class EveryPinCarriesItsEvidence(unittest.TestCase):

    def test_no_pin_is_asserted_without_a_centre_row_behind_it(self):
        for (home, away), pin in W.PINNED_PAIRS.items():
            ev = pin['evidence']
            self.assertEqual(ev['source'], 'pinned')
            self.assertEqual(ev['votes'], 0)
            self.assertTrue(ev.get('centre_match_key'), '%s v %s has no centre row recorded' % (home, away))
            self.assertIn('ys:%s' % pin['home'], ev['centre_match_key'])
            self.assertIn('ys:%s' % pin['away'], ev['centre_match_key'])
            self.assertTrue(ev.get('note'))

    def test_the_five_refused_fixtures_are_pinned(self):
        for home, away in (('الغرافة', 'النصر'), ('الأهلي', 'شباب الأهلي دبي'), ('بلاكبرن', 'نورويتش سيتي'),
                           ('سلوفان براتيسلافا', 'شاختار دونتسك'), ('لاسك لينز', 'فنربخشة')):
            self.assertIn((W.norm(home), W.norm(away)), W.PINNED_PAIRS,
                          '%s v %s is not pinned' % (home, away))


if __name__ == '__main__':
    unittest.main()
