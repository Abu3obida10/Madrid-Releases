#!/usr/bin/env python3
"""The satellite line the card shows beside the channel name, and where every number in it came from.

The match data states the broadcaster by name and nothing else: no source reads a transponder. The line comes
from the registry (`channels_frequencies.json`) asked with the one key a channel name folds to, and these pin the
four answers it can give - the marked primary line, the only line in a row, a null with the reason it is null, and
a name that folds to no key at all. They also pin what the resolver refuses: no near spelling, and no line taken
from `channel_alt`, because that field is a second station on the same fixture rather than a second spelling of
the first (owner 2026-12-15, measured on the centre's own rows).
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import build_match_details_feed as feed  # noqa: E402
import channel_name_key as nk  # noqa: E402


def registry(rows):
    by_key, _conflicts = nk.index(rows)
    return (by_key, {c.get('channel_id'): c for c in rows})


def chan(cid, ar, sats, aliases=None, ledger=None):
    return {'channel_id': cid, 'channel_ar': ar, 'ledger_name': ledger, 'aliases_ar': aliases, 'satellites': sats}


def line(sat, pos, freq, pol, primary=True, source='directory'):
    """A line as the registry records it: the transponder and where it was read from (owner 2026-12-17)."""
    out = {'satellite': sat, 'position': pos, 'frequency': freq, 'polarity': pol, 'primary_line': primary}
    if source:
        out['freq_source'] = source
    return out


TWO_LINES = [chan('beinsports3', 'بي إن سبورت 3',
                  [line("Es'hail-2", '26.0E', 10810, 'H', False),
                   line('Eutelsat 8 West B', '8.0W', 11013, 'H', True)])]


class TheLine(unittest.TestCase):
    def test_the_marked_primary_is_the_one_published(self):
        got, why = feed.tuning_from_the_registry('بي إن سبورت 3', registry=registry(TWO_LINES))
        self.assertEqual(why, 'ok')
        self.assertEqual(got['satellite'], 'Eutelsat 8 West B')
        self.assertEqual(got['frequency'], 11013)
        self.assertEqual(got['polarity'], 'H')
        self.assertEqual(got['position'], '8.0W')
        self.assertEqual(got['via'], 'name')
        self.assertEqual(got['line_source'], 'primary_line')

    def test_a_row_with_one_line_and_no_primary_marked_publishes_that_line(self):
        rows = [chan('one', 'قناة واحدة', [line('Nilesat 201', '7.0W', 11919, 'H', None)])]
        got, why = feed.tuning_from_the_registry('قناة واحدة', registry=registry(rows))
        self.assertEqual(why, 'ok')
        self.assertEqual(got['frequency'], 11919)
        self.assertEqual(got['line_source'], 'only_line')

    def test_a_line_that_names_no_source_publishes_no_number(self):
        """Owner 2026-12-17 (parent): a transponder nobody sourced is not published.

        The satellite and the position stay - they say which channel this is - and the numbers a receiver would
        tune to are null, because a frequency with no source reads on a card exactly like one that was checked.
        """
        rows = [chan('anon', 'قناة بلا مصدر', [line('Nilesat 201', '7.0W', 11919, 'H', True, source=None)])]
        got, why = feed.tuning_from_the_registry('قناة بلا مصدر', registry=registry(rows))
        self.assertEqual(why, 'the_line_names_no_source')
        self.assertIsNone(got['frequency'])
        self.assertIsNone(got['polarity'])
        self.assertIsNone(got['source'])
        self.assertEqual(got['satellite'], 'Nilesat 201')

    def test_two_lines_with_no_primary_is_null_and_not_a_pick(self):
        rows = [chan('two', 'قناة سطرين', [line('A', '26.0E', 1, 'H', None), line('B', '7.0W', 2, 'V', None)])]
        got, why = feed.tuning_from_the_registry('قناة سطرين', registry=registry(rows))
        self.assertIsNone(got)
        self.assertEqual(why, 'more_than_one_line_and_no_primary')

    def test_an_app_channel_has_no_line_and_says_so(self):
        rows = [chan('tod', 'تود', [])]
        got, why = feed.tuning_from_the_registry('تود', registry=registry(rows))
        self.assertIsNone(got)
        self.assertEqual(why, 'in_the_registry_with_no_line')

    def test_a_name_the_registry_does_not_carry_is_null(self):
        got, why = feed.tuning_from_the_registry('نادي مجهول 9', registry=registry(TWO_LINES))
        self.assertIsNone(got)
        self.assertEqual(why, 'no_key_in_the_registry')

    def test_a_near_spelling_is_not_a_match(self):
        # «بي إن سبورت ٣» with an Arabic-Indic digit is not the registry's «بي إن سبورت 3»: the fold does not
        # rewrite digits, so this is a name the registry does not carry and the answer is null.
        got, why = feed.tuning_from_the_registry('بي إن سبورت ٣', registry=registry(TWO_LINES))
        self.assertIsNone(got)
        self.assertEqual(why, 'no_key_in_the_registry')

    def test_an_alias_the_registry_carries_does_resolve(self):
        rows = [chan('alkassone', 'الكأس 1', [line('Nilesat 201', '7.0W', 11919, 'H', True)],
                     aliases=['Al Kass One'], ledger='Alkass 1')]
        got, why = feed.tuning_from_the_registry('Al Kass One', registry=registry(rows))
        self.assertEqual(why, 'ok')
        self.assertEqual(got['frequency'], 11919)


class TheBlock(unittest.TestCase):
    def rec(self, **over):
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

    def test_the_block_carries_the_line_beside_the_name(self):
        block = feed.channel_block(self.rec(), '2026-12-10T11:43:41Z')
        self.assertEqual(block['name_ar'], 'بي إن سبورت 3')
        self.assertEqual(block['tuning']['satellite'], 'Eutelsat 8 West B')
        self.assertEqual(block['tuning']['frequency'], 11013)
        self.assertEqual(block['tuning']['polarity'], 'H')
        self.assertNotIn('tuning_absent', block)

    def test_a_channel_with_no_line_publishes_null_and_the_reason(self):
        block = feed.channel_block(self.rec(channel_ar='اسم مش في السجل', channel_primary='اسم مش في السجل',
                                            channel_alt='MBC ACTION'), '2026-12-10T11:43:41Z')
        self.assertIsNone(block['tuning'])
        self.assertEqual(block['tuning_absent'], 'no_key_in_the_registry')

    def test_a_channel_in_the_registry_with_no_line_says_so(self):
        # 2026-12-15: «شاهد» reaches the registry as an alias of `shahid` and that row carries no line yet, so the
        # reason the card publishes is the registry's own state, not a missing key. The test above keeps the
        # missing-key case with a name the registry really does not carry.
        block = feed.channel_block(self.rec(channel_ar='شاهد', channel_primary='شاهد',
                                            channel_alt='MBC ACTION'), '2026-12-10T11:43:41Z')
        self.assertIsNone(block['tuning'])
        self.assertEqual(block['tuning_absent'], 'in_the_registry_with_no_line')

    def test_the_alt_is_not_used_even_when_it_resolves(self):
        # the row states a station the registry does not carry, and an alt that does: the line stays null,
        # because a frequency printed for another station is a wrong number on this card.
        block = feed.channel_block(self.rec(channel_ar='اسم مش في السجل', channel_primary='اسم مش في السجل',
                                            channel_alt='Al Kass One'), '2026-12-10T11:43:41Z')
        self.assertIsNone(block['tuning'])
        self.assertEqual(block['tuning_absent'], 'no_key_in_the_registry')


if __name__ == '__main__':
    unittest.main()
