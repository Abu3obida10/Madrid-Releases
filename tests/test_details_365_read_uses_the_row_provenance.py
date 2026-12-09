#!/usr/bin/env python3
"""A fixture the resolver file no longer names is still read from the 365 game id its own values name.

On the served index of 2026-12-09T21:57:09Z, 57 rows stopped on `venue`. Every one of them carried a 365 game id
in the venue's own provenance, every one of them was absent from data/fixture_365_ids.json, and the endpoint
returned a stadium for all 57 when read. The row held the id; the build did not use it, so the row stopped and
kept a value instead of restating it. The same holds for a block that is present and lacks a published path:
`referee.name_latin` on a row whose rebuilt referee carries only an Arabic name.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import build_match_details_feed as feed  # noqa: E402

GAME_URL = ('https://webws.365scores.com/web/game/?appTypeId=5&langId=27&timezoneName=Africa/Cairo'
            '&userCountryId=63&sports=1&gameId=4806898')


def a_row_read_from_the_365_game():
    return {'match_key': 'k',
            'venue': {'name_ar': 'فرانسو حريري', 'capacity': 40000,
                      'provenance': {'name_ar': {'source': feed.S_365, 'source_url': GAME_URL,
                                                 'read_at_utc': '2026-12-08T14:24:08Z'}},
                      'sources': [{'source': feed.S_365, 'source_url': GAME_URL,
                                   'read_at_utc': '2026-12-08T14:24:08Z'}]}}


class TheRowKeepsTheIdItWasReadFrom(unittest.TestCase):
    def test_the_id_is_taken_from_the_venue_provenance(self):
        self.assertEqual(feed.provenance_365_id(a_row_read_from_the_365_game()), 4806898)

    def test_the_id_is_taken_from_the_referee_provenance(self):
        doc = {'referee': {'name_latin': 'Sami Al Jurays',
                           'provenance': {'name_latin': {'source_url': GAME_URL}}}}
        self.assertEqual(feed.provenance_365_id(doc), 4806898)

    def test_a_page_that_is_not_the_365_game_names_no_id(self):
        doc = {'venue': {'provenance': {'name_ar': {'source_url': 'https://www.fotmob.com/match/4818347'}}}}
        self.assertIsNone(feed.provenance_365_id(doc))

    def test_a_row_with_no_provenance_names_no_id(self):
        self.assertIsNone(feed.provenance_365_id({'venue': {'name_ar': 'استاد'}}))
        self.assertIsNone(feed.provenance_365_id(None))


class WhichIdTheReadUses(unittest.TestCase):
    def test_the_resolver_file_answers_first(self):
        self.assertEqual(feed.id_for_read({'match_key': 'k'}, {'k': 111}, a_row_read_from_the_365_game()),
                         (111, 'resolver'))

    def test_a_fixture_the_resolver_dropped_falls_back_to_its_own_provenance(self):
        self.assertEqual(feed.id_for_read({'match_key': 'k'}, {}, a_row_read_from_the_365_game()),
                         (4806898, 'provenance'))

    def test_a_row_with_no_id_anywhere_is_not_read(self):
        self.assertEqual(feed.id_for_read({'match_key': 'k'}, {}, {'venue': {}}), (None, None))


class TheReadIsAskedForWhenAPublishedPathWent(unittest.TestCase):
    def test_all_three_blocks_present_but_a_published_path_missing_is_a_read(self):
        prev = {'venue': {'name_ar': 'استاد'}, 'referee': {'name_latin': 'Sami Al Jurays'},
                'round': {'value': 'الجولة 3'}}
        now = {'venue': {'name_ar': 'استاد'}, 'referee': {'name_ar': 'سامي'}, 'round': {'value': 'الجولة 3'}}
        self.assertTrue(feed.needs_365(now, prev))

    def test_a_row_that_restates_everything_is_not_read(self):
        prev = {'venue': {'name_ar': 'استاد'}, 'referee': {'name_latin': 'Sami'},
                'round': {'value': 'الجولة 3'}}
        now = {'venue': {'name_ar': 'استاد'}, 'referee': {'name_latin': 'Sami'},
               'round': {'value': 'الجولة 3'}}
        self.assertFalse(feed.needs_365(now, prev))

    def test_a_missing_block_is_a_read(self):
        self.assertTrue(feed.needs_365({'venue': {'name_ar': 'استاد'}}, {}))

    def test_a_row_with_nothing_published_is_not_a_read_on_that_ground(self):
        self.assertFalse(feed.needs_365({'venue': {'name_ar': 'a'}, 'referee': {'name_latin': 'b'},
                                         'round': {'value': 'c'}}, None))


if __name__ == '__main__':
    unittest.main()
