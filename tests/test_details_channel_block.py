#!/usr/bin/env python3
"""The broadcaster the centre states reaches the document, beside the commentator it already carried.

The document carried the commentator and not the channel: the card had the man talking and no station carrying
him, although the centre states both on the same row from the same read. These pin the block, the second channel
published beside the first, the two lists that disagree keeping both readings, the row that publishes nothing
because the centre states nothing, and the source every value names.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import build_match_details_feed as feed  # noqa: E402


def centre_row(**over):
    rec = {'match_key': '2026-12-10|18:00|ys:101752|ys:101745',
           'channel_ar': 'بي إن سبورت 3',
           'channel_primary': 'بي إن سبورت 3',
           'channel_alt': 'TIME Sport',
           'channel_others': [],
           'channel_disputed': None,
           'channel_provenance': {'source': 'match_channels', 'source_label': 'match_channels.json'},
           'channel_read_at_utc': '2026-12-10T09:12:00Z'}
    rec.update(over)
    return rec


class ChannelBlock(unittest.TestCase):
    def test_a_stated_channel_is_published_with_the_second_one_the_centre_also_states(self):
        block = feed.channel_block(centre_row(), '2026-12-10T11:43:41Z')
        self.assertEqual(block['name_ar'], 'بي إن سبورت 3')
        self.assertEqual(block['name_ar_source'], 'source')
        self.assertEqual(block['alt_ar'], 'TIME Sport')
        self.assertEqual(block['sources'][0]['source'], 'match_channels.json')
        self.assertEqual(block['sources'][0]['read_at_utc'], '2026-12-10T09:12:00Z')

    def test_detail_source_names_the_file_its_build_time_and_the_value_read_time(self):
        block = feed.channel_block(centre_row(), '2026-12-10T11:43:41Z')
        self.assertEqual(block['detail_source']['file'], 'match_center.json')
        self.assertEqual(block['detail_source']['file_updated_at'], '2026-12-10T11:43:41Z')
        self.assertEqual(block['detail_source']['value_read_at_utc'], '2026-12-10T09:12:00Z')

    def test_a_value_with_no_read_time_says_so_instead_of_borrowing_the_file_time(self):
        block = feed.channel_block(centre_row(channel_read_at_utc=None), '2026-12-10T11:43:41Z')
        self.assertIsNone(block['detail_source']['value_read_at_utc'])
        self.assertEqual(block['detail_source']['file_updated_at'], '2026-12-10T11:43:41Z')

    def test_two_lists_that_disagree_keep_both_readings_and_the_reason(self):
        block = feed.channel_block(centre_row(channel_disputed=[
            {'channel': 'MBC شاهد | رياضة', 'source': 'btolat (list)', 'role': 'conflicting, 1 source'}]))
        self.assertEqual(block['name_ar'], 'بي إن سبورت 3')
        self.assertEqual(block['dispute']['values'][0]['channel'], 'MBC شاهد | رياضة')
        self.assertIn('neither is chosen', block['dispute']['rule'])

    def test_extra_channels_are_published_beside_the_primary_one(self):
        block = feed.channel_block(centre_row(channel_others=['SSS 1', 'Dubai Sports 3']))
        self.assertEqual(block['others_ar'], ['SSS 1', 'Dubai Sports 3'])

    def test_the_state_and_its_note_travel_with_the_name(self):
        block = feed.channel_block(centre_row(channel_state='not_announced_yet',
                                              channel_state_note_ar='القناة لم تُعلن بعد'))
        self.assertEqual(block['state'], 'not_announced_yet')
        self.assertEqual(block['state_note_ar'], 'القناة لم تُعلن بعد')

    def test_a_row_that_states_no_channel_publishes_no_block(self):
        self.assertIsNone(feed.channel_block({'match_key': 'x', 'channel_ar': '  ', 'channel_others': []}))

    def test_primary_is_used_when_the_arabic_name_is_absent_and_nothing_is_invented(self):
        block = feed.channel_block(centre_row(channel_ar=None))
        self.assertEqual(block['name_ar'], 'بي إن سبورت 3')
        block = feed.channel_block(centre_row(channel_ar=None, channel_primary=None, channel_alt=None))
        self.assertIsNone(block)


if __name__ == '__main__':
    unittest.main()
