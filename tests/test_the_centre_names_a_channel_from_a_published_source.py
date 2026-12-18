#!/usr/bin/env python3
"""The Arabic name a channel carries comes from a published source, kept in this lane's own file.

Owner 2026-12-18 (parent 03:09 Cairo): the registry belongs to the feed lane and two writers on one file is how a
value gets overwritten, so the names this lane can source live in `data/centre_channel_names_ar.json` and are read
first. Nothing there is a translation: every entry carries the url it was read from, and an entry without one is not
read at all. Measured on the 00:43:22Z centre: 394 rows carried a channel_ar and 30 said `named_not_in_registry`;
with the overlay and the other-name fallback in place, 421 carry one and 6 still do not.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_match_center as b  # noqa: E402


class TheOverlayAnswers(unittest.TestCase):
    def test_a_published_name_is_read_from_the_overlay(self):
        self.assertEqual('ديما سبورت 3', b.registry_channel_name('Diema Sport 3'))
        self.assertEqual('أرينا سبورت 8', b.registry_channel_name('Arena Sport 8 HRV'))
        self.assertEqual('نوفا سبورت 2', b.registry_channel_name('Nova Sports 2'))
        self.assertEqual('إليفن سبورت 1', b.registry_channel_name('Eleven Sports 1'))

    def test_a_second_spelling_is_the_same_channel(self):
        for spelling in ('إيليفن سبورت', 'إيلفين سبورت'):
            self.assertEqual('إليفن سبورت', b.registry_channel_name(spelling), spelling)

    def test_a_label_with_no_published_arabic_name_is_left_alone(self):
        for label in ('M+ LaLiga 4', 'M+ LaLiga 2', 'M+ Liga de Campeones 3', 'Sky Sport Arena'):
            self.assertEqual(label, b.registry_channel_name(label), label)

    def test_every_entry_names_its_source(self):
        with open(os.path.join(ROOT, 'data', 'centre_channel_names_ar.json'), encoding='utf-8') as f:
            doc = json.load(f)
        for ch in doc['channels']:
            self.assertTrue(str(ch.get('source_url') or '').strip(), ch.get('label'))
            self.assertTrue(str(ch.get('read_at_utc') or '').strip(), ch.get('label'))
            self.assertNotRegex(str(ch.get('channel_ar') or ''), r'[A-Za-z]', 'a Latin name in an _ar field: %r' % ch)


class TheRowNamesTheOtherChannelItCarries(unittest.TestCase):
    def _row(self, **kw):
        row = {'match_key': 'K', 'status': 'finished', 'channel_state': 'named_not_in_registry',
               'channel_primary': 'Kayo Sports', 'channel_alt': 'إس تي سي تي في', 'channel_ar': None}
        row.update(kw)
        return row

    def test_the_arabic_channel_on_the_row_reaches_the_card(self):
        rows = [self._row()]
        b.fill_the_display_name_from_the_primary(rows, {})
        self.assertEqual('إس تي سي تي في', rows[0]['channel_ar'])
        self.assertEqual('alt_fallback', rows[0]['channel_ar_source'])
        self.assertEqual('announced', rows[0]['channel_state'])

    def test_a_named_row_never_keeps_the_nameless_state(self):
        rows = [self._row(channel_primary='Diema Sport 3', channel_alt=None)]
        b.fill_the_display_name_from_the_primary(rows, {})
        self.assertEqual('ديما سبورت 3', rows[0]['channel_ar'])
        self.assertEqual('announced', rows[0]['channel_state'])

    def test_a_row_with_nothing_arabic_stays_stated_absent(self):
        rows = [self._row(channel_primary='M+ LaLiga 4', channel_alt=None)]
        b.fill_the_display_name_from_the_primary(rows, {})
        self.assertIsNone(rows[0]['channel_ar'])
        self.assertEqual('named_not_in_registry', rows[0]['channel_state'])


if __name__ == '__main__':
    unittest.main()
