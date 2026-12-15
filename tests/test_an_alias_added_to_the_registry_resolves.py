#!/usr/bin/env python3
"""A spelling the card prints reaches the registry as an alias of the row that already carries the channel.

Owner 2026-12-15 (parent): «قنوات الكأس» is printed on the card and the registry carries the channel as «الكأس 1»
with «Al Kass One» among its aliases, so the card's spelling is added to that row. The builder is not taught to
fall back to `channel_alt` instead: measured on the centre's 390 rows that carry a channel, that field names a
second station on the same fixture, and eight of the nine rows it would have filled carried another broadcaster's
transponder.

These pin the script that does it: the alias lands on the row and the name index resolves it, a second run adds
nothing, an id the file does not carry writes nothing at all, and the published registry carries the spelling.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import add_channel_alias as alias_script  # noqa: E402
import channel_name_key as nk  # noqa: E402


def doc():
    return {'channels': [
        {'channel_id': 'alkassone', 'channel_ar': 'الكأس 1', 'ledger_name': 'Alkass 1',
         'aliases_ar': ['Al Kass One'],
         'satellites': [{'satellite': 'Nilesat 201', 'position': '7.0W', 'frequency': 11919,
                         'polarity': 'H', 'primary_line': True}]},
        {'channel_id': 'other', 'channel_ar': 'قناة تانية', 'ledger_name': None, 'aliases_ar': [],
         'satellites': []}],
        'counts': {}}


class TheAlias(unittest.TestCase):
    def test_the_spelling_lands_on_the_row_and_the_index_resolves_it(self):
        d = doc()
        report = alias_script.add(d, 'alkassone', 'قنوات الكأس')
        self.assertTrue(report['added'])
        self.assertEqual(report['resolves_to'], 'alkassone')
        self.assertIn('قنوات الكأس', d['channels'][0]['aliases_ar'])
        self.assertEqual(d['name_index'][nk.key('قنوات الكأس')], 'alkassone')

    def test_a_second_run_adds_nothing(self):
        d = doc()
        alias_script.add(d, 'alkassone', 'قنوات الكأس')
        report = alias_script.add(d, 'alkassone', 'قنوات الكأس')
        self.assertFalse(report['added'])
        self.assertEqual(report['already_carried_as'], 'قنوات الكأس')
        self.assertEqual(d['channels'][0]['aliases_ar'].count('قنوات الكأس'), 1)

    def test_a_spelling_the_row_already_carries_is_not_added_twice(self):
        d = doc()
        report = alias_script.add(d, 'alkassone', 'الكأس 1')
        self.assertFalse(report['added'])
        self.assertEqual(report['already_carried_as'], 'الكأس 1')

    def test_an_id_the_file_does_not_carry_raises_and_writes_nothing(self):
        d = doc()
        before = json.dumps(d, sort_keys=True)
        with self.assertRaises(KeyError):
            alias_script.add(d, 'no-such-channel', 'اسم')
        self.assertEqual(json.dumps(d, sort_keys=True), before)

    def test_an_empty_spelling_raises(self):
        with self.assertRaises(ValueError):
            alias_script.add(doc(), 'alkassone', '   ')


class TheUndo(unittest.TestCase):
    def test_a_spelling_is_taken_off_the_row_and_the_index_stops_resolving_it(self):
        d = doc()
        alias_script.add(d, 'other', 'قنوات الكأس')
        self.assertEqual(d['name_index'][nk.key('قنوات الكأس')], 'other')
        report = alias_script.remove(d, 'other', 'قنوات الكأس')
        self.assertTrue(report['removed'])
        self.assertNotIn('قنوات الكأس', d['channels'][1]['aliases_ar'])
        self.assertNotEqual(d['name_index'].get(nk.key('قنوات الكأس')), 'other')

    def test_removing_a_spelling_the_row_does_not_carry_says_so(self):
        d = doc()
        report = alias_script.remove(d, 'other', 'اسم مش موجود')
        self.assertFalse(report['removed'])
        self.assertEqual(report['aliases_ar'], [])

    def test_an_id_the_file_does_not_carry_raises_and_writes_nothing(self):
        d = doc()
        before = json.dumps(d, sort_keys=True)
        with self.assertRaises(KeyError):
            alias_script.remove(d, 'no-such-channel', 'اسم')
        self.assertEqual(json.dumps(d, sort_keys=True), before)


class ThePublishedRegistry(unittest.TestCase):
    def test_the_card_spelling_resolves_to_the_channel_that_carries_the_lines(self):
        with open(os.path.join(ROOT, 'channels_frequencies.json'), encoding='utf-8') as f:
            published = json.load(f)
        row = next(c for c in published['channels'] if c.get('channel_id') == 'alkassone')
        self.assertIn('قنوات الكأس', row.get('aliases_ar') or [])
        self.assertEqual(published['name_index'][nk.key('قنوات الكأس')], 'alkassone')
        self.assertTrue(row.get('satellites'), 'the row the spelling resolves to carries no line')

    def test_the_platform_word_belongs_to_the_platform_and_not_to_the_channel_it_was_mistyped_on(self):
        # 2026-12-15: the «شاهد» alias was added to alkassone by mistake, and a card printing «شاهد» would then have
        # been given Al Kass's transponder. It belongs on the app row, which carries no line at all.
        with open(os.path.join(ROOT, 'channels_frequencies.json'), encoding='utf-8') as f:
            published = json.load(f)
        self.assertEqual(published['name_index'][nk.key('شاهد')], 'shahid')
        alkass = next(c for c in published['channels'] if c.get('channel_id') == 'alkassone')
        self.assertNotIn('شاهد', alkass.get('aliases_ar') or [])


if __name__ == '__main__':
    unittest.main()
