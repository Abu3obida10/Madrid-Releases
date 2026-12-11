"""A listing read that names no zone states no time.

Pipeline parent 2026-12-11: `2026-12-17|18:00|ys:494050|ys:9867` (كأس ملك إسبانيا) published 18:00Z six days out,
resting on a day listing whose raw clock was 12:00 م and which named no zone at all. Its own `value_utc` was
2026-12-16T20:00Z - a UTC invented from an offset nobody supplied - and the row still called itself `recorded`,
because `reading_states_the_time` only asked whether some read carried a value equal to the published time.

A listing read states a clock and the zone it printed that clock in. With no zone there is no conversion, so the
read may not support a kickoff at all: it is not counted among the row's sources of the time, and a row resting
only on such reads is `unrecorded` with the reason on the row. The published time is kept: the fix writes beside
the original, it does not erase it.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import kickoff_policy as kp  # noqa: E402

KEY = '2026-12-17|18:00|ys:494050|ys:9867'
LISTING_URL = 'https://www.ysscores.com/ar/match_date_to?December 17,2026'


def listing_read(**over):
    src = {'kind': kp.KIND_LISTING_READ, 'feed': 'ys_day', 'url': LISTING_URL,
           'read_at_utc': '2026-12-08T12:32:25Z', 'value_utc': '2026-12-17T18:00:00Z',
           'match_id': '6844018', 'listing_day': '2026-12-17', 'raw_clock': '12:00 م'}
    src.update(over)
    return src


def row(**over):
    rec = {'match_key': KEY, 'kickoff_utc': '2026-12-17T18:00:00Z',
           'kickoff_sources': [listing_read()], 'kickoff_state': kp.STATE_RECORDED}
    rec.update(over)
    return rec


class AListingReadWithNoZoneStatesNoTime(unittest.TestCase):
    def test_a_regionless_listing_read_names_no_zone(self):
        self.assertIsNone(kp.source_zone(listing_read()))
        self.assertFalse(kp.states_a_zone(listing_read()))

    def test_a_listing_read_that_names_its_zone_states_it(self):
        self.assertTrue(kp.states_a_zone(listing_read(source_display_zone='Asia/Riyadh')))
        self.assertTrue(kp.states_a_zone(listing_read(clock_zone='Asia/Riyadh')))

    def test_a_read_of_the_fixtures_own_page_is_left_alone(self):
        own = {'kind': kp.KIND_OWN_READ, 'url': 'https://www.ysscores.com/ar/match/6844018/x',
               'read_at_utc': '2026-12-08T12:32:25Z', 'value_utc': '2026-12-17T18:00:00Z'}
        self.assertTrue(kp.states_a_zone(own))

    def test_a_regionless_read_does_not_state_the_time(self):
        rec = row()
        self.assertFalse(kp.reading_states_the_time(rec))
        rec['kickoff_sources'] = [listing_read(source_display_zone='Asia/Riyadh')]
        self.assertTrue(kp.reading_states_the_time(rec))

    def test_the_row_resting_only_on_it_is_unrecorded_and_keeps_its_time(self):
        rec = row()
        kp.finalise_row(rec)
        self.assertEqual(rec['kickoff_state'], kp.STATE_UNRECORDED)
        self.assertEqual(rec['kickoff_evidence'].get('why'), 'the_listing_names_no_zone')
        self.assertEqual(rec['kickoff_evidence'].get('state'), kp.STATE_UNRECORDED)
        self.assertEqual(rec['kickoff_utc'], '2026-12-17T18:00:00Z')
        # the read itself is kept, and it now says why it states no time: the gate counts a row that said why
        # apart from a row that said nothing (feed_gate.validate_feeds.check_clock_zone_coverage)
        src = rec['kickoff_sources'][0]
        for k, v in listing_read().items():
            self.assertEqual(src[k], v, k)
        self.assertIn('states no zone', src['zone_absent_reason'])
        self.assertIn('December 17,2026', src['zone_absent_reason'])

    def test_a_row_resting_on_a_regioned_read_stays_recorded(self):
        rec = row(kickoff_sources=[listing_read(source_display_zone='Asia/Riyadh')])
        kp.finalise_row(rec)
        self.assertEqual(rec['kickoff_state'], kp.STATE_RECORDED)
        self.assertNotIn('why', rec['kickoff_evidence'])

    def test_a_regionless_read_is_still_named_as_the_page_the_row_was_read_from(self):
        """The rule is about the TIME, not about where the row's time came from.

        Hiding the page would undo the work that put a source on 417 rows: a row that says `unrecorded` and also
        names the page it read is more honest than a row that says `unrecorded` and names nothing.
        """
        rec = row()
        kind = kp.record_source(rec)
        self.assertEqual(kind, kp.KIND_LISTING_READ)
        self.assertEqual(rec.get('kickoff_source'), LISTING_URL)
        self.assertEqual(rec.get('kickoff_source_read_at'), '2026-12-08T12:32:25Z')
        # ...and it still does not state the time
        self.assertEqual(rec['kickoff_state'] if rec.get('kickoff_state') else kp.STATE_RECORDED,
                         kp.STATE_RECORDED)
        kp.finalise_row(rec)
        self.assertEqual(rec['kickoff_state'], kp.STATE_UNRECORDED)

    def test_a_regioned_read_is_still_named(self):
        rec = row(kickoff_sources=[listing_read(source_display_zone='Asia/Riyadh')])
        kind = kp.record_source(rec)
        self.assertEqual(kind, kp.KIND_LISTING_READ)
        self.assertEqual(rec.get('kickoff_source'), LISTING_URL)


if __name__ == '__main__':
    unittest.main()
