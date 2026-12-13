"""A time two independent sources agree on beats a time one listing read printed.

Owner 2026-12-13 (parent): three FA Cup third-round ties were published at 15:00Z from ONE read of one ysscores day
listing (`read_count: 1`, the same minute on 30 of 41 rows that day) while two other sources agreed on different
times for them. The rule is evidence order, not a choice between sources, and the case that does nothing matters as
much as the two that change a row: a batch that really kicks off together is a real batch.
"""
import importlib.util
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

_spec = importlib.util.spec_from_file_location('kickoff_policy', os.path.join(ROOT, 'scripts',
                                                                              'kickoff_policy.py'))
kp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(kp)

OURS = '2027-01-09T15:00:00Z'
THEIRS = '2027-01-09T12:15:00Z'


def listing(value=OURS, clock='09:00 ص', read_at='2026-12-10T11:30:44Z'):
    return {'kind': 'listing_read', 'url': 'https://www.ysscores.com/ar/match_date_to?January 9,2027',
            'read_at_utc': read_at, 'raw_clock': clock, 'value_utc': value,
            'listing_day': '2027-01-09', 'source_display_zone': 'America/Chicago',
            'source_display_zone_kind': 'reader_locale'}


def source(url, value, read_at='2026-12-12T09:00:00Z'):
    return {'kind': 'own_read', 'url': url, 'read_at_utc': read_at, 'value_utc': value}


def row(sources, kickoff=OURS, read_count=1):
    return {'match_key': '2027-01-09|15:00|ys:8455|ys:10260', 'date': '2027-01-09',
            'canon': '%s|ys:8455|ys:10260' % kickoff,
            'kickoff_utc': kickoff, 'kickoff_state': 'recorded', 'kickoff_time_unknown': False,
            'kickoff_evidence': {'state': 'recorded', 'read_count': read_count,
                                 'first_read_at_utc': '2026-12-10T11:30:44Z'},
            'kickoff_sources': sources}


class TheEvidenceOrder(unittest.TestCase):
    def test_two_sources_agreeing_beat_one_listing_read(self):
        rec = row([listing(), source('https://www.filgoal.com/matches/1', THEIRS),
                   source('https://www.goal.com/ar/match/2', THEIRS)])
        out = kp.prefer_two_sources_over_one_listing([rec])
        self.assertEqual(out['adopted'], 1)
        self.assertEqual(rec['kickoff_utc'], THEIRS, 'the time two sources state was not adopted')
        self.assertEqual(rec['kickoff_replaced_from']['value_utc'], OURS,
                         'the time we published before has to stay on the row')
        self.assertEqual(rec['kickoff_replaced_from']['raw_clock'], '09:00 ص')
        self.assertEqual(len(rec['kickoff_replaced_from']['sources']), 2)
        self.assertEqual(rec['kickoff_source_count'], 2)
        self.assertIn('|12:15|', rec['match_key'], 'a corrected kickoff re-keys the row')
        self.assertIn('2027-01-09|15:00|ys:8455|ys:10260', rec['legacy_keys'])
        self.assertFalse(rec['kickoff_time_unknown'])

    def test_one_listing_read_and_no_other_source_is_left_alone(self):
        rec = row([listing()])
        out = kp.prefer_two_sources_over_one_listing([rec])
        self.assertEqual(out['left'], 1)
        self.assertEqual(rec['kickoff_utc'], OURS, 'a repeated clock is not by itself evidence of anything')
        self.assertNotIn('kickoff_replaced_from', rec)

    def test_a_repeated_read_of_the_same_batch_is_not_touched(self):
        rec = row([listing(), listing(read_at='2026-12-11T08:00:00Z')], read_count=2)
        out = kp.prefer_two_sources_over_one_listing([rec])
        self.assertEqual(out['left'], 1)
        self.assertEqual(rec['kickoff_utc'], OURS)

    def test_one_disagreeing_source_and_nothing_else_publishes_no_time(self):
        rec = row([listing(), source('https://www.filgoal.com/matches/1', THEIRS)])
        out = kp.prefer_two_sources_over_one_listing([rec])
        self.assertEqual(out['unknown'], 1)
        self.assertIsNone(rec['kickoff_utc'], 'one read against one page is not a decision')
        self.assertTrue(rec['kickoff_time_unknown'])
        self.assertEqual(rec['kickoff_state'], 'not_announced')
        self.assertIn('|NA|', rec['match_key'])
        self.assertTrue(rec['kickoff_reason_ar'])

    def test_two_sources_agreeing_on_the_published_time_change_nothing(self):
        rec = row([listing(), source('https://www.filgoal.com/matches/1', OURS),
                   source('https://www.goal.com/ar/match/2', OURS)])
        out = kp.prefer_two_sources_over_one_listing([rec])
        self.assertEqual(out['left'], 1)
        self.assertEqual(rec['kickoff_utc'], OURS)

    def test_a_row_that_already_has_two_reads_is_not_this_case(self):
        rec = row([listing(), listing(value=OURS, read_at='2026-12-11T08:00:00Z')])
        self.assertFalse(kp.rests_on_one_listing_read(rec))


if __name__ == '__main__':
    unittest.main()
