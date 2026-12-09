#!/usr/bin/env python3
"""A block this build read again from the page the row already cites is published, not carried.

The venue on 57 rows stopped on `venue` was read from the 365 game endpoint in an earlier cycle. Reading the
same endpoint again does not produce a different value: it produces the same value with this cycle's read time,
and the row that keeps the older copy publishes a read time that is no longer true - while `absent_dropped`
beside it says no source stated the field. The block is published when nothing but the read time changed, and
held when any value changed.

A row stopped for a name this build writes about its own work is the second half: `note_nested` returns every
path that went, so unioning its return into `stopped.fields` put read records and a retired status block into
the stop list, and the row published the previous file while naming nothing missing from the fixture.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import build_match_details_feed as feed  # noqa: E402

GAME_URL = ('https://webws.365scores.com/web/game/?appTypeId=5&langId=27&timezoneName=Africa/Cairo'
            '&userCountryId=63&sports=1&gameId=4806898')


def venue(name='فرانسو حريري', capacity=40000, read='2026-12-08T14:24:08Z'):
    return {'name_ar': name, 'capacity': capacity,
            'provenance': {'name_ar': {'source': feed.S_365, 'source_url': GAME_URL, 'read_at_utc': read}},
            'sources': [{'source': feed.S_365, 'source_url': GAME_URL, 'read_at_utc': read}]}


class TheSameValueReadAgainIsNotAChangedValue(unittest.TestCase):
    def test_the_same_block_with_a_newer_read_is_restated(self):
        self.assertTrue(feed.restate_same_source(venue(), venue(read='2026-12-09T22:20:08Z')))

    def test_a_changed_capacity_is_not_restated(self):
        self.assertFalse(feed.restate_same_source(venue(), venue(capacity=41000, read='2026-12-09T22:20:08Z')))

    def test_a_changed_name_is_not_restated(self):
        self.assertFalse(feed.restate_same_source(venue(), venue(name='ملعب آخر',
                                                                read='2026-12-09T22:20:08Z')))

    def test_another_page_is_not_the_same_read(self):
        other = venue(read='2026-12-09T22:20:08Z')
        other['provenance']['name_ar']['source_url'] = GAME_URL.replace('4806898', '4902725')
        self.assertFalse(feed.restate_same_source(venue(), other))

    def test_an_older_read_does_not_replace_a_newer_one(self):
        self.assertFalse(feed.restate_same_source(venue(read='2026-12-09T22:20:08Z'), venue()))


class ANameTheBuildWritesIsNotAField(unittest.TestCase):
    def test_a_read_record_is_not_a_loss(self):
        self.assertFalse(feed.is_loss('first_read.why'))

    def test_a_retired_status_block_is_not_a_loss(self):
        self.assertFalse(feed.is_loss('status_365.value'))

    def test_the_venue_itself_is_still_a_loss(self):
        self.assertTrue(feed.is_loss('venue'))


class TheBlockIsReadAgainWhenItsOnlyReadIsOlderThanTheRow(unittest.TestCase):
    def test_a_carried_block_asks_for_a_read(self):
        doc = {'venue': venue(), 'referee': {'name_latin': 'x'}, 'round': {'value': 'الجولة 1'}}
        prev = {'written_at': '2026-12-09T21:57:09Z'}
        self.assertTrue(feed.needs_365(doc, prev))

    def test_a_block_read_in_the_write_that_published_it_does_not(self):
        doc = {'venue': venue(read='2026-12-09T22:20:08Z'), 'referee': {'name_latin': 'x'},
               'round': {'value': 'الجولة 1'}}
        prev = {'written_at': '2026-12-09T21:57:09Z'}
        self.assertFalse(feed.needs_365(doc, prev))


class AFreshBlockDropsTheRemovalRecordItReplaced(unittest.TestCase):
    def test_the_fill_removes_the_venue_record(self):
        doc = {'absent_dropped': {'venue': 'the sources read this cycle state no venue for this fixture'},
               'home_ar': 'أ', 'away_ar': 'ب'}
        game = {'_read_at_utc': '2026-12-09T22:20:08Z',
                'game': {'homeCompetitor': {'name': 'أ'}, 'awayCompetitor': {'name': 'ب'},
                         'venue': {'name': 'فرانسو حريري', 'capacity': 40000}}}
        feed.fill_from_365(doc, game, 4806898, restate=True)
        self.assertNotIn('venue', doc.get('absent_dropped') or {})
        self.assertEqual(doc['venue']['name_ar'], 'فرانسو حريري')


if __name__ == '__main__':
    unittest.main()
