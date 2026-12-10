#!/usr/bin/env python3
"""A document says when the oldest thing it serves was read, and names the fields that cannot say.

`written_at` is when the file was written. A reader takes it for the age of what is inside, and on a row the centre
holds the values are the ones an earlier build read: measured on 2026-12-10, the oldest read behind a published
field was six days older than the file, `stats` on 121 of 121 held rows and `h2h` on 250 documents with no read
time at all. So the document states `data_as_of` from the stamps its values already carry, and every field that
carries a value without a stamp is named in `data_as_of_absent` instead of being skipped - a skipped field makes
the oldest real read look newer than it is, which is the one error the field exists to prevent.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import build_match_details_feed as feed  # noqa: E402


class TestDataAsOf(unittest.TestCase):
    def test_the_oldest_read_wins(self):
        doc = {'round': {'value': 'الأسبوع 20', 'read_at_utc': '2026-12-10T13:32:12Z'},
               'stats': {'rows': [{'sources': [{'read_at_utc': '2026-12-04T08:00:00Z'}]}]},
               'score': {'home': 1, 'away': 0, 'as_of': '2026-12-10T13:01:33Z'}}
        oldest, unstamped = feed.stamp_data_as_of(doc)
        self.assertEqual('2026-12-04T08:00:00Z', oldest)
        self.assertEqual({}, unstamped)

    def test_a_field_with_a_null_stamp_is_named_and_does_not_win_or_lose_the_oldest(self):
        # The case the field exists for: a block that declares a read time and leaves it empty must not be skipped
        # (which would make the document look fresher than the field it cannot date) and must not be counted as a
        # read either. The oldest stays the field that really was read, the older one.
        doc = {'venue': {'name_ar': 'ديبديل', 'provenance': {'name_ar': {'read_at_utc': None}}},
               'round': {'value': 'الأسبوع 20', 'read_at_utc': '2026-12-01T06:00:00Z'},
               'referee': {'name_latin': 'Matt Donohue',
                           'provenance': {'name_latin': {'read_at_utc': '2026-12-08T06:33:46Z'}}}}
        oldest, unstamped = feed.stamp_data_as_of(doc)
        self.assertEqual('2026-12-01T06:00:00Z', oldest)
        self.assertIn('venue', unstamped)
        self.assertTrue(unstamped['venue'].startswith('read_time_is_null:'), unstamped['venue'])

    def test_a_block_with_no_read_time_at_all_says_that(self):
        doc = {'coaches': {'home': {'name_ar': 'بول هيكنبوتوم'}},
               'round': {'value': 'الأسبوع 20', 'read_at_utc': '2026-12-01T06:00:00Z'}}
        oldest, unstamped = feed.stamp_data_as_of(doc)
        self.assertEqual('2026-12-01T06:00:00Z', oldest)
        self.assertTrue(unstamped['coaches'].startswith('states_no_read_time:'), unstamped['coaches'])

    def test_a_field_that_holds_nothing_is_not_named(self):
        doc = {'venue': None, 'referee': {}, 'goals': [],
               'round': {'value': 'الأسبوع 20', 'read_at_utc': '2026-12-01T06:00:00Z'}}
        oldest, unstamped = feed.stamp_data_as_of(doc)
        self.assertEqual('2026-12-01T06:00:00Z', oldest)
        self.assertEqual({}, unstamped)

    def test_a_document_with_nothing_stamped_has_no_age_to_state(self):
        doc = {'coaches': {'home': {'name_ar': 'x'}}}
        oldest, unstamped = feed.stamp_data_as_of(doc)
        self.assertIsNone(oldest)
        self.assertEqual(['coaches'], list(unstamped))

    def test_the_age_is_written_on_the_document(self):
        doc = {'round': {'value': 'الأسبوع 20', 'read_at_utc': '2026-12-01T06:00:00Z'},
               'venue': {'name_ar': 'x'}}
        feed.stamp_data_as_of(doc)
        self.assertEqual('2026-12-01T06:00:00Z', doc['data_as_of'])
        self.assertIn('venue', doc['data_as_of_absent'])


class TestTheH2HBlockStatesWhenItWasRead(unittest.TestCase):
    FIXTURE = {
        'match_key': '2026-12-09|19:45|ys:8411|ys:8462',
        'state': 'ok',
        'finished_matches': 3,
        'source': 'FotMob match page (head-to-head block)',
        'source_url': 'https://www.fotmob.com/match/5836992',
        'read_at_utc': '2026-12-10T13:38:06Z',
        'matches': [{'utc': '2026-02-07T15:01:00.000Z', 'home_id': 8411, 'away_id': 8462,
                     'score_home': 1, 'score_away': 0, 'league_latin': 'Championship',
                     'home_ar': 'بريستون نورث إيند', 'away_ar': 'بورتسموث'}],
    }

    def test_the_block_carries_the_read_time_of_the_entry_it_was_built_from(self):
        block = feed.h2h_block(dict(self.FIXTURE))
        self.assertTrue(block)
        self.assertEqual('2026-12-10T13:38:06Z', block.get('read_at_utc'))
        self.assertEqual('https://www.fotmob.com/match/5836992', block.get('source_url'))

    def test_a_block_with_no_read_time_in_its_entry_does_not_invent_one(self):
        fixture = dict(self.FIXTURE)
        fixture.pop('read_at_utc')
        block = feed.h2h_block(fixture)
        self.assertTrue(block)
        self.assertIsNone(block.get('read_at_utc'))

    def test_the_head_to_head_read_counts_toward_the_document_age(self):
        # h2h is the oldest read on the row, so the document's age is h2h's - the block that used to carry no
        # stamp is now the field that states the age.
        doc = {'h2h': {'matches': [{'utc': 'x'}], 'read_at_utc': '2026-12-04T06:00:00Z'},
               'round': {'value': 'الأسبوع 20', 'read_at_utc': '2026-12-10T13:32:12Z'}}
        oldest, unstamped = feed.stamp_data_as_of(doc)
        self.assertEqual('2026-12-04T06:00:00Z', oldest)
        self.assertEqual({}, unstamped)


if __name__ == '__main__':
    unittest.main()
