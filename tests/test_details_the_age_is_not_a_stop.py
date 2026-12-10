#!/usr/bin/env python3
"""The age of a row's content is a mark this build writes, never a field a page stopped stating.

`data_as_of` and `data_as_of_absent` are computed at write time from stamps already on the row, so they differ from
the published document on every build. The stop rule reads a changed path as a published value that went missing, so
the 15:37Z build held 371 extra rows - 654 stopped where there had been 283 - and every one of those stops named
`data_as_of` first. A stop that names a mark buries the one that names a field.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import build_match_details_feed as feed  # noqa: E402


class TestTheAgeIsABuildMark(unittest.TestCase):
    def test_the_age_is_a_build_stamp(self):
        self.assertTrue(feed.is_a_build_stamp('data_as_of'))

    def test_the_named_fields_of_a_block_with_no_read_time_are_build_stamps_too(self):
        self.assertTrue(feed.is_a_build_stamp('data_as_of_absent.channel'))
        self.assertTrue(feed.is_a_build_stamp('data_as_of_absent.goals'))

    def test_a_row_that_differs_only_in_its_age_is_not_stopped(self):
        published = {'match_key': 'k', 'written_at': '2026-12-10T13:00:00Z',
                     'data_as_of': '2026-12-04T07:08:28Z', 'data_as_of_absent': {'channel': 'read_time_is_null'},
                     'venue': {'name_ar': 'ديبديل', 'provenance': {'name_ar': {'read_at_utc': '2026-12-10T06:00:00Z'}}}}
        now = {'match_key': 'k', 'written_at': '2026-12-10T15:37:00Z',
               'data_as_of': '2026-12-04T07:08:28Z', 'data_as_of_absent': {'channel': 'read_time_is_null'},
               'venue': {'name_ar': 'ديبديل', 'provenance': {'name_ar': {'read_at_utc': '2026-12-10T14:00:00Z'}}}}
        stopped = feed.note_nested(now, published)
        self.assertFalse([f for f in stopped if f.split('.')[0] in ('data_as_of', 'data_as_of_absent')], stopped)

    def test_a_field_that_really_went_missing_still_stops_the_row(self):
        published = {'match_key': 'k', 'venue': {'name_ar': 'ديبديل'}, 'referee': {'name_latin': 'Matt Donohue'}}
        now = {'match_key': 'k', 'venue': {'name_ar': 'ديبديل'}}
        stopped = feed.note_nested(now, published)
        self.assertIn('referee.name_latin', stopped)


if __name__ == '__main__':
    unittest.main()
