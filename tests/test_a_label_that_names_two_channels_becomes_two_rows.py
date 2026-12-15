#!/usr/bin/env python3
"""A label that names two channels becomes two rows, and each row prints its own line.

Owner 2026-12-15 (parent): the guide listed `Sport TV 1 (Å TV 1)` as one name. The Portuguese `Sport TV 1` is on
Hispasat 30W-5 30.0W 12360 H and the parenthetical name is a Slovenian channel on Eutelsat 16D 16.0E 11231 V, both
stated by `sat_feeds.json` (satellites from `sat_frequencies.json`). One `discovered` row carried both names and no
line, so the clean Portuguese name resolved to a row that could never show it was that channel.

These pin the split and the script that makes it: each name resolves to exactly one row, each row's published line
comes from its own `satellites` array, the feeds that carry the clean name land on the new row, and neither the row
creator nor the line setter overwrites a row that already carries something.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import add_a_channel_row_with_its_own_line as row_script  # noqa: E402
import build_match_details_feed as feed  # noqa: E402
import channel_name_key as nk  # noqa: E402

REGISTRY = os.path.join(ROOT, "channels_frequencies.json")
CHANNELS = os.path.join(ROOT, "match_channels.json")

PORTUGUESE = ('Hispasat 30W-5', '30.0W', 12360, 'H')
SLOVENIAN = ('Eutelsat 16D', '16.0E', 11231, 'V')


def published():
    with open(REGISTRY, encoding="utf-8") as f:
        return json.load(f)


def row_of(doc, channel_id):
    return next(c for c in doc['channels'] if c.get('channel_id') == channel_id)


def line_tuple(line):
    return (line.get('satellite'), line.get('position'), line.get('frequency') or line.get('frequency_mhz'),
            line.get('polarity'))


class TheSplit(unittest.TestCase):
    def test_the_clean_name_resolves_to_the_portuguese_row(self):
        by_key, _ = nk.index(published()['channels'])
        self.assertEqual(by_key.get(nk.key('Sport TV 1')), 'sporttv1')

    def test_the_parenthetical_name_resolves_to_the_slovenian_row(self):
        by_key, _ = nk.index(published()['channels'])
        self.assertEqual(by_key.get(nk.key('Sport TV 1 (Å TV 1)')), 'sporttv1tv1')

    def test_the_short_slovenian_name_resolves_to_the_slovenian_row_only(self):
        by_key, _ = nk.index(published()['channels'])
        self.assertEqual(by_key.get(nk.key('Å TV 1')), 'sporttv1tv1')

    def test_neither_name_is_carried_by_two_rows(self):
        d = published()
        wanted = {nk.key('Sport TV 1'), nk.key('Å TV 1'), nk.key('Sport TV 1 (Å TV 1)')}
        for key in wanted:
            carriers = [c.get('channel_id') for c in d['channels']
                        if key in [nk.key(c.get('channel_ar'))] + [nk.key(a) for a in (c.get('aliases_ar') or [])]]
            self.assertEqual(len(carriers), 1, '%s is carried by %r' % (key, carriers))

    def test_each_row_carries_its_own_line(self):
        d = published()
        self.assertEqual([line_tuple(l) for l in row_of(d, 'sporttv1')['satellites']], [PORTUGUESE])
        self.assertEqual([line_tuple(l) for l in row_of(d, 'sporttv1tv1')['satellites']], [SLOVENIAN])

    def test_the_published_block_takes_each_rows_own_line(self):
        portuguese, why_pt = feed.tuning_from_the_registry('Sport TV 1')
        slovenian, why_si = feed.tuning_from_the_registry('Å TV 1')
        self.assertEqual(why_pt, 'ok')
        self.assertEqual(why_si, 'ok')
        self.assertEqual((portuguese['satellite'], portuguese['position'], portuguese['frequency'],
                          portuguese['polarity']), PORTUGUESE)
        self.assertEqual((slovenian['satellite'], slovenian['position'], slovenian['frequency'],
                          slovenian['polarity']), SLOVENIAN)

    def test_the_feed_carrying_the_clean_name_lands_on_the_new_row(self):
        # One fixture carries the label, in `pairs` and in `broadcasts` (the same station twice). Its cached
        # `channel_id` in that file is still `sporttv1tv1` until the channels lane re-reads it; the registry is what
        # decides where the name resolves.
        with open(CHANNELS, encoding="utf-8") as f:
            mc = json.load(f)
        places = [(i, 'pairs') for i, m in enumerate(mc.get('matches', []))
                  for p in (m.get('pairs') or []) if p.get('channel') == 'Sport TV 1']
        places += [(i, 'broadcasts') for i, m in enumerate(mc.get('matches', []))
                   for b in (m.get('broadcasts') or []) if b.get('channel') == 'Sport TV 1']
        self.assertEqual(len({i for i, _ in places}), 1)
        self.assertEqual(len(places), 2)
        by_key, _ = nk.index(published()['channels'])
        self.assertEqual(by_key.get(nk.key('Sport TV 1')), 'sporttv1')


class TheScript(unittest.TestCase):
    def line(self):
        return row_script.line_from_a_feed('Hispasat 30W-5', '30.0W', 12360, 'H', 27500, 'sat_feeds.json')

    def doc(self):
        return {'channels': [{'channel_id': 'sporttv1tv1', 'channel_ar': 'Sport TV 1 (Å TV 1)',
                              'aliases_ar': [], 'satellites': []}], 'counts': {}}

    def test_a_new_row_lands_with_its_line_and_the_index_resolves_it(self):
        d = self.doc()
        report = row_script.add_row(d, 'sporttv1', 'Sport TV 1', self.line())
        self.assertTrue(report['added'])
        self.assertEqual(report['resolves_to'], 'sporttv1')
        self.assertEqual(d['name_index'][nk.key('Sport TV 1')], 'sporttv1')
        self.assertEqual(d['name_index'][nk.key('Sport TV 1 (Å TV 1)')], 'sporttv1tv1')

    def test_the_line_keeps_the_source_it_came_from(self):
        line = self.line()
        self.assertEqual(line['sources'], ['sat_feeds.json'])
        self.assertEqual(line['status'], 'recorded')
        self.assertFalse(line['verified_in_round'])

    def test_an_id_the_file_already_carries_raises(self):
        with self.assertRaises(KeyError):
            row_script.add_row(self.doc(), 'sporttv1tv1', 'Sport TV 1 (Å TV 1)', self.line())

    def test_a_row_that_already_carries_a_line_is_not_overwritten(self):
        d = self.doc()
        row_script.add_row(d, 'sporttv1', 'Sport TV 1', self.line())
        with self.assertRaises(ValueError):
            row_script.give_a_row_its_line(d, 'sporttv1', self.line())

    def test_a_line_with_no_satellite_is_refused(self):
        with self.assertRaises(ValueError):
            row_script.line_from_a_feed('', '30.0W', 12360, 'H', 27500, 'sat_feeds.json')


class TheSecondLabel(unittest.TestCase):
    """The same pattern on `Sport TV 2 ( Å TV 2 )`, with one honest difference: no source states its line."""

    def test_the_clean_name_resolves_to_the_portuguese_row(self):
        by_key, _ = nk.index(published()['channels'])
        self.assertEqual(by_key.get(nk.key('Sport TV 2')), 'sporttv2')

    def test_the_parenthetical_name_resolves_to_its_own_row(self):
        by_key, _ = nk.index(published()['channels'])
        self.assertEqual(by_key.get(nk.key('Sport TV 2 ( Å TV 2 )')), 'sporttv2atv2')
        self.assertEqual(by_key.get(nk.key('Å TV 2')), 'sporttv2atv2')

    def test_neither_name_is_carried_by_two_rows(self):
        d = published()
        wanted = {nk.key('Sport TV 2'), nk.key('Å TV 2'), nk.key('Sport TV 2 ( Å TV 2 )')}
        for key in wanted:
            carriers = [c.get('channel_id') for c in d['channels']
                        if key in [nk.key(c.get('channel_ar'))] + [nk.key(a) for a in (c.get('aliases_ar') or [])]]
            self.assertEqual(len(carriers), 1, '%s is carried by %r' % (key, carriers))
        self.assertNotIn('name_conflicts', d)

    def test_the_portuguese_row_carries_the_line_the_feed_states(self):
        d = published()
        self.assertEqual([line_tuple(l) for l in row_of(d, 'sporttv2')['satellites']], [PORTUGUESE])
        block, why = feed.tuning_from_the_registry('Sport TV 2')
        self.assertEqual(why, 'ok')
        self.assertEqual((block['satellite'], block['position'], block['frequency'], block['polarity']), PORTUGUESE)

    def test_the_parenthetical_row_states_that_no_source_gave_it_a_line(self):
        d = published()
        row = row_of(d, 'sporttv2atv2')
        self.assertEqual(row['satellites'], [])
        self.assertTrue(str((row.get('line_absent') or {}).get('why') or '').strip())
        block, why = feed.tuning_from_the_registry('Å TV 2')
        self.assertIsNone(block)
        self.assertEqual(why, 'in_the_registry_with_no_line')

    def test_the_feeds_carrying_the_clean_name_land_on_the_portuguese_row(self):
        with open(CHANNELS, encoding="utf-8") as f:
            mc = json.load(f)
        places = [i for i, m in enumerate(mc.get('matches', []))
                  for p in (m.get('pairs') or []) if p.get('channel') == 'Sport TV 2']
        self.assertEqual(len(places), 4)
        by_key, _ = nk.index(published()['channels'])
        self.assertEqual({by_key.get(nk.key('Sport TV 2'))}, {'sporttv2'})

    def test_a_row_can_be_created_with_no_line_and_says_why(self):
        d = {'channels': [{'channel_id': 'sporttv2', 'channel_ar': 'Sport TV 2', 'aliases_ar': [],
                           'satellites': []}], 'counts': {}}
        report = row_script.add_row(d, 'sporttv2atv2', 'Sport TV 2 ( Å TV 2 )', None,
                                    aliases=['Å TV 2'], line_absent_why='no source states a transponder')
        self.assertEqual(report['lines'], 0)
        row = next(c for c in d['channels'] if c['channel_id'] == 'sporttv2atv2')
        self.assertEqual(row['satellites'], [])
        self.assertEqual(row['line_absent']['why'], 'no source states a transponder')
        self.assertEqual(d['name_index'][nk.key('Å TV 2')], 'sporttv2atv2')


if __name__ == '__main__':
    unittest.main()


class TheFeedFill(unittest.TestCase):
    """`--from-feed`: take the line a feed states for a row, or record why there is none."""

    def setUp(self):
        import tempfile
        self.root = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.root, 'pipeline'))
        with open(os.path.join(self.root, 'pipeline', 'kingofsat_channels.json'), 'w', encoding='utf-8') as f:
            json.dump({'our_channels': [
                {'channel_id': 'kosrow', 'channel_ar': 'KOS Row', 'entries': [
                    {'position': '13.0E', 'frequency_mhz': 11200.0, 'polarity': 'H', 'satellite': 'Hot Bird 13F'}]},
                {'channel_id': 'noteonly', 'channel_ar': 'Note Only', 'note': 'no satellite entry (app-only platform)'},
                {'channel_id': 'posonly', 'channel_ar': 'Pos Only', 'entries': [
                    {'position': '13.0E', 'frequency_mhz': 11300.0, 'polarity': 'V'}]}]}, f)
        with open(os.path.join(self.root, 'channel_sat_map.json'), 'w', encoding='utf-8') as f:
            json.dump({'channels': [{'id': 'maprow', 'name': 'Map Row', 'country': 'Spain', 'satellites': [
                {'satellite': 'Astra 1P', 'position': '19.2E', 'frequency_mhz': 10817.5, 'polarity': 'V'}]}]}, f)
        with open(os.path.join(self.root, 'frequencies.json'), 'w', encoding='utf-8') as f:
            json.dump({'rows': [{'sat': 'Hellas Sat 39E', 'name': 'Freq Row', 'freq': '12251', 'pol': 'V', 'sr': '30000'}]}, f)

    def doc(self, channel_id='kosrow', name='KOS Row'):
        return {'channels': [{'channel_id': channel_id, 'channel_ar': name, 'aliases_ar': [], 'satellites': []}],
                'counts': {}}

    def test_a_kingofsat_entry_is_taken_by_id(self):
        report = row_script.fill_from_the_feeds(self.doc(), 'kosrow', root=self.root)
        self.assertEqual(report['lines'], 1)
        self.assertIn('kingofsat_channels.json', report['source'])

    def test_a_map_entry_is_taken_by_id(self):
        report = row_script.fill_from_the_feeds(self.doc('maprow', 'Map Row'), 'maprow', root=self.root)
        self.assertEqual(report['lines'], 1)
        self.assertIn('channel_sat_map.json', report['source'])

    def test_a_frequencies_row_is_taken_by_exact_name(self):
        report = row_script.fill_from_the_feeds(self.doc('freqrow', 'Freq Row'), 'freqrow', root=self.root)
        self.assertEqual(report['lines'], 1)
        self.assertIn('frequencies.json', report['source'])

    def test_an_entry_with_no_satellite_name_is_not_used(self):
        report = row_script.fill_from_the_feeds(self.doc('posonly', 'Pos Only'), 'posonly', root=self.root)
        self.assertEqual(report['lines'], 0)
        self.assertIsNone(report['source'])

    def test_no_feed_line_records_the_reason_and_names_the_files(self):
        report = row_script.fill_from_the_feeds(self.doc('noteonly', 'Note Only'), 'noteonly', root=self.root)
        self.assertEqual(report['lines'], 0)
        self.assertIn('kingofsat_channels.json', report['line_absent'])
        self.assertIn('frequencies.json', report['line_absent'])

    def test_a_row_that_already_carries_a_line_is_refused(self):
        d = self.doc()
        row_script.fill_from_the_feeds(d, 'kosrow', root=self.root)
        with self.assertRaises(ValueError):
            row_script.fill_from_the_feeds(d, 'kosrow', root=self.root)

    def test_absence_is_never_recorded_over_a_line(self):
        d = self.doc()
        row_script.fill_from_the_feeds(d, 'kosrow', root=self.root)
        with self.assertRaises(ValueError):
            row_script.record_line_absent(d, 'kosrow', 'because')
