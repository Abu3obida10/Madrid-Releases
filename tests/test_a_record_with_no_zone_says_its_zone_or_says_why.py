"""A kickoff record that names its source and no zone either says its zone or says why it cannot.

Pipeline parent 2026-12-11: for `2026-12-10|18:00|ys:101752|ys:101745` the zone, the clock and the time all come
from the row's own note ("20:00 القاهرة (18:00 UTC)"), and the published kickoff does not move; for
`2026-12-17|18:00|ys:494050|ys:9867` the page states no zone, so the record is absent with its reason, and "GET
/ar/fixtures مش مصدر زون" is written into the code so the next reader does not try the session label again.

What is pinned here: the row's own statement is the only source used, the row's published time is not moved by either
step, a superseded read is left alone, a second run writes nothing new, and the gate counts a record that says why
apart from a record that says nothing.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (os.path.join(ROOT, 'scripts'), os.path.join(ROOT, 'scripts', 'feed_gate')):
    if p not in sys.path:
        sys.path.insert(0, p)

import repair_kickoff_records as R  # noqa: E402
import validate_feeds as V          # noqa: E402

NOTE_ROW = '2026-12-10|18:00|ys:101752|ys:101745'
ABSENT_ROW = '2026-12-17|18:00|ys:494050|ys:9867'
PAGE = 'https://www.ysscores.com/ar/match_date_to?December 10,2026'


def note_doc(extra=None):
    block = {'kind': 'listing_read', 'feed': 'ys_day', 'url': PAGE,
             'read_at_utc': '2026-12-09T05:06:09Z', 'value_utc': '2026-12-10T20:00:00Z'}
    block.update(extra or {})
    return {'matches': [{'match_key': NOTE_ROW, 'kickoff_utc': '2026-12-10T18:00:00Z',
                         'kickoff_sources': [block]}]}


def absent_doc():
    return {'matches': [{'match_key': ABSENT_ROW, 'kickoff_utc': '2026-12-17T18:00:00Z',
                         'kickoff_sources': [{'kind': 'listing_read', 'feed': 'ys_day',
                                              'url': 'https://www.ysscores.com/ar/match_date_to?December 17,2026',
                                              'read_at_utc': '2026-12-10T21:24:03Z',
                                              'value_utc': '2026-12-17T18:00:00Z'}]}]}


class TheZoneTheRowStates(unittest.TestCase):
    def test_the_block_takes_the_zone_and_the_clock_the_row_states(self):
        doc = note_doc()
        R.stamp_the_zone_less_records(doc)
        src = doc['matches'][0]['kickoff_sources'][0]
        self.assertEqual(src['source_display_zone'], 'Africa/Cairo')
        self.assertEqual(src['source_display_zone_kind'], 'venue')
        self.assertEqual(src['raw_clock'], '20:00')
        self.assertIn('20:00', src['zone_from'])

    def test_the_block_is_brought_to_the_time_the_row_publishes(self):
        doc = note_doc()
        R.stamp_the_zone_less_records(doc)
        src = doc['matches'][0]['kickoff_sources'][0]
        self.assertEqual(src['value_utc'], '2026-12-10T18:00:00Z')
        self.assertEqual(src['value_utc_was'], '2026-12-10T20:00:00Z')
        self.assertEqual(src['value_rule'], R.ROW_NOTE)

    def test_the_rows_published_kickoff_does_not_move(self):
        doc = note_doc()
        R.stamp_the_zone_less_records(doc)
        self.assertEqual(doc['matches'][0]['kickoff_utc'], '2026-12-10T18:00:00Z')

    def test_the_block_now_converts(self):
        doc = note_doc()
        R.stamp_the_zone_less_records(doc)
        self.assertIs(V._read_converts(doc['matches'][0]['kickoff_sources'][0]), True)

    def test_a_second_run_writes_nothing_new(self):
        doc = note_doc()
        R.stamp_the_zone_less_records(doc)
        before = json.dumps(doc, sort_keys=True, ensure_ascii=False)
        self.assertEqual(R.stamp_the_zone_less_records(doc), [])
        self.assertEqual(json.dumps(doc, sort_keys=True, ensure_ascii=False), before)

    def test_a_superseded_read_is_left_alone(self):
        doc = note_doc({'superseded': True})
        self.assertEqual(R.stamp_the_zone_less_records(doc), [])
        self.assertNotIn('source_display_zone', doc['matches'][0]['kickoff_sources'][0])


class ThePageThatStatesNoZone(unittest.TestCase):
    def test_the_record_is_absent_and_names_the_page_and_what_it_says(self):
        doc = absent_doc()
        out = R.stamp_the_zone_less_records(doc)
        src = doc['matches'][0]['kickoff_sources'][0]
        self.assertIn('match_date_to?December 17,2026', src['zone_absent_reason'])
        self.assertIn('/ar/fixtures', src['zone_absent_reason'])
        self.assertNotIn('source_display_zone', src)
        self.assertEqual(src['value_utc'], '2026-12-17T18:00:00Z')
        self.assertEqual(len([x for x in out if x.get('absent')]), 1)

    def test_a_superseded_read_gets_its_own_page_in_the_reason(self):
        doc = absent_doc()
        doc['matches'][0]['kickoff_sources'].insert(0, {
            'kind': 'listing_read', 'feed': 'ys_day', 'superseded': True,
            'url': 'https://www.ysscores.com/ar/match_date_to?December 16,2026',
            'read_at_utc': '2026-12-08T12:32:25Z', 'value_utc': '2026-12-16T20:00:00Z'})
        out = R.stamp_the_zone_less_records(doc)
        first = doc['matches'][0]['kickoff_sources'][0]
        self.assertIn('December 16,2026', first['zone_absent_reason'])
        self.assertEqual(len([x for x in out if x.get('absent')]), 2)

    def test_it_says_it_once(self):
        doc = absent_doc()
        R.stamp_the_zone_less_records(doc)
        self.assertEqual(R.stamp_the_zone_less_records(doc), [])


class TheGateTellsSayingWhyFromSayingNothing(unittest.TestCase):
    def _rows(self, extra_row):
        rows = []
        for i in range(V.CLOCK_ZONE_COVERAGE - 1):
            rows.append(('k%d' % i, {'match_key': 'k%d' % i,
                                     'kickoff_sources': [{'source_display_zone': 'America/Los_Angeles'}]}))
        rows.append(extra_row)
        return rows

    def test_a_row_that_says_why_is_counted_apart_from_a_silent_one(self):
        res = {'errors': [], 'warnings': [], 'metrics': {}}
        rows = self._rows(('kx', {'match_key': 'kx',
                                  'kickoff_sources': [{'zone_absent_reason': 'the page states none'}]}))
        V.check_clock_zone_coverage(res, rows, {})
        self.assertEqual([e['check'] for e in res['errors']], ['clock_zone_absent_with_reason'])
        self.assertEqual(res['errors'][0]['count'], 1)

    def test_a_silent_row_still_fails(self):
        res = {'errors': [], 'warnings': [], 'metrics': {}}
        rows = self._rows(('kx', {'match_key': 'kx', 'kickoff_sources': [{'kind': 'listing_read'}]}))
        V.check_clock_zone_coverage(res, rows, {})
        self.assertEqual([e['check'] for e in res['errors']], ['clock_zone_missing_on_a_row_with_sources'])

    def test_the_new_count_is_reported_and_never_blocks(self):
        self.assertIn('clock_zone_absent_with_reason', V.REPORTING_CHECKS)


if __name__ == '__main__':
    unittest.main()
