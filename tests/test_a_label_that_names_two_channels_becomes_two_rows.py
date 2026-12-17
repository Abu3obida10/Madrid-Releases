#!/usr/bin/env python3
"""A label that names two channels becomes two rows, and a row publishes only a whole line.

Owner 2026-12-15 (parent): the guide listed `Sport TV 1 (Å TV 1)` as one name. The Portuguese `Sport TV 1` and the
parenthetical Slovenian channel are two channels, so the registry carries two rows and each name resolves to exactly
one of them.

Owner 2026-12-15 (main, after the schema caught it): a line is published only when the source that has it states the
whole shape - satellite, position, frequency, polarity, symbol rate, FEC, system, encryption, source. The two sources
this repo has for those channels state a transponder and no FEC and no system, and the one source with the whole line
(`pipeline/kingofsat_channels.json`'s directory) has no entry for them. So the rows keep their identity and say in
their own words why no line is published. A partial line looks finished on a card, and that is worse than no line.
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


def published():
    with open(REGISTRY, encoding="utf-8") as f:
        return json.load(f)


def row_of(doc, channel_id):
    return next(c for c in doc['channels'] if c.get('channel_id') == channel_id)


def centre_names():
    """Every channel name the served centre states, from both the pair and the broadcast side of a match."""
    with open(CHANNELS, encoding="utf-8") as f:
        mc = json.load(f)
    out = []
    for m in mc.get('matches', []):
        out += [p.get('channel') for p in (m.get('pairs') or [])]
        out += [b.get('channel') for b in (m.get('broadcasts') or [])]
    return [str(n).strip() for n in out if str(n or '').strip()]


def resolves(name):
    by_key, _ = nk.index(published()['channels'])
    return by_key.get(nk.key(name))


class TheSplit(unittest.TestCase):
    def test_the_clean_name_resolves_to_the_portuguese_row(self):
        by_key, _ = nk.index(published()['channels'])
        self.assertEqual(by_key.get(nk.key('Sport TV 1')), 'sporttv1')

    def test_the_parenthetical_name_resolves_to_the_slovenian_row(self):
        by_key, _ = nk.index(published()['channels'])
        self.assertEqual(by_key.get(nk.key('Sport TV 1 (Å TV 1)')), 'sporttv1tv1')
        self.assertEqual(by_key.get(nk.key('Å TV 1')), 'sporttv1tv1')

    def test_neither_name_is_carried_by_two_rows(self):
        d = published()
        wanted = {nk.key('Sport TV 1'), nk.key('Å TV 1'), nk.key('Sport TV 1 (Å TV 1)')}
        for key in wanted:
            carriers = [c.get('channel_id') for c in d['channels']
                        if key in [nk.key(c.get('channel_ar'))] + [nk.key(a) for a in (c.get('aliases_ar') or [])]]
            self.assertEqual(len(carriers), 1, '%s is carried by %r' % (key, carriers))

    def test_each_row_publishes_a_line_only_where_a_source_states_one(self):
        """Owner 2026-12-17 (parent): the transponder decides which channel a row is, and a row that has one names
        where it was read. Measured on the published registry: `sporttv1` carries two whole lines, both read from
        the directory, and `sporttv1tv1` carries none and says why. The assertion this replaces expected `[]` for
        both rows, which was true only while neither had been read.
        """
        d = published()
        pt = row_of(d, 'sporttv1')
        self.assertEqual(len(pt['satellites']), 2)
        for line in pt['satellites']:
            self.assertTrue(feed.line_names_its_source(line), line.get('position'))
        si = row_of(d, 'sporttv1tv1')
        self.assertEqual(si['satellites'], [])
        self.assertTrue(str((si.get('line_absent') or {}).get('why') or '').strip())

    def test_the_published_block_names_the_source_it_read_the_transponder_from(self):
        """Owner 2026-12-17 (parent): a row publishes a tuning value only when the line says where it was read.

        `sporttv1` carries the Hispasat line with the directory as its source, so the block publishes it and names
        that source; the Slovenian row carries no line, so its block is null and says which state that is.
        """
        block, why = feed.tuning_from_the_registry('Sport TV 1')
        self.assertEqual(why, 'ok')
        self.assertEqual(block['frequency'], 12360.3)
        self.assertEqual(block['polarity'], 'H')
        self.assertEqual(block['source'], 'directory')
        for name in ('Sport TV 1 (Å TV 1)', 'Å TV 1'):
            block, why = feed.tuning_from_the_registry(name)
            self.assertIsNone(block, name)
            self.assertEqual(why, 'in_the_registry_with_no_line', name)

    def test_the_centre_names_each_row_and_neither_name_lands_on_the_other(self):
        """A count of fixtures is a sample of the centre and grows with it; the rule is which row a name lands on.

        Owner 2026-12-17 (parent): the number here was `1` and the centre grew past it. What must hold on every row
        the centre carries is the direction: the clean name lands on the Portuguese row, the parenthetical one on the
        Slovenian row, and never the other way round.
        """
        named = [n for n in centre_names()
                 if nk.key(n) in (nk.key('Sport TV 1'), nk.key('Sport TV 1 (Å TV 1)'), nk.key('Å TV 1'))]
        self.assertTrue(named, 'the centre names the channel on no row at all')
        for name in named:
            want = 'sporttv1' if nk.key(name) == nk.key('Sport TV 1') else 'sporttv1tv1'
            self.assertEqual(resolves(name), want, name)


class TheSecondLabel(unittest.TestCase):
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

    def test_neither_row_publishes_a_partial_line(self):
        """Measured 2026-12-17: `sporttv2` carries one whole sourced line; the Slovenian row carries none and says
        why. What must never happen is a line that states some of the shape - satellite, position and a number with
        no FEC, no system and no source - because that reads on a card as a finished line.
        """
        d = published()
        pt = row_of(d, 'sporttv2')
        self.assertEqual(len(pt['satellites']), 1)
        line = pt['satellites'][0]
        for field in ('satellite', 'position', 'frequency', 'polarity', 'symbol_rate', 'fec', 'system'):
            self.assertTrue(line.get(field) not in (None, ''), '%s is missing on the line' % field)
        self.assertTrue(feed.line_names_its_source(line))
        si = row_of(d, 'sporttv2atv2')
        self.assertEqual(si['satellites'], [])
        self.assertTrue(str((si.get('line_absent') or {}).get('why') or '').strip())

    def test_the_feeds_carrying_the_clean_name_land_on_the_portuguese_row(self):
        """The rule, not the count: every row the centre names this way lands on the Portuguese row, and the
        parenthetical spelling never does. The number 4 this replaces was a sample of one afternoon's centre.
        """
        named = [n for n in centre_names()
                 if nk.key(n) in (nk.key('Sport TV 2'), nk.key('Sport TV 2 ( Å TV 2 )'), nk.key('Å TV 2'))]
        self.assertTrue(named, 'the centre names the channel on no row at all')
        for name in named:
            want = 'sporttv2' if nk.key(name) == nk.key('Sport TV 2') else 'sporttv2atv2'
            self.assertEqual(resolves(name), want, name)


class TheScript(unittest.TestCase):
    def line(self):
        return row_script.line_from_a_feed('Hispasat 30W-5', '30.0W', 12360, 'H', 27500, 'sat_feeds.json')

    def doc(self):
        return {'channels': [{'channel_id': 'sporttv1tv1', 'channel_ar': 'Sport TV 1 (Å TV 1)',
                              'aliases_ar': [], 'satellites': []}], 'counts': {}}

    def test_a_new_row_lands_and_the_index_resolves_it(self):
        d = self.doc()
        report = row_script.add_row(d, 'sporttv1', 'Sport TV 1', None, line_absent_why='no whole line')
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

    def test_a_line_with_no_satellite_is_refused(self):
        with self.assertRaises(ValueError):
            row_script.line_from_a_feed('', '30.0W', 12360, 'H', 27500, 'sat_feeds.json')


class TheFeedFill(unittest.TestCase):
    """A line comes only from the source that states the whole shape, and the rest is recorded as what it lacked."""

    def setUp(self):
        import tempfile
        self.root = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.root, 'pipeline'))
        with open(os.path.join(self.root, 'pipeline', 'kingofsat_channels.json'), 'w', encoding='utf-8') as f:
            json.dump({'directory': [
                {'position': '13.0E', 'satellite': 'Hot Bird 13F', 'frequency_mhz': 11200.0, 'polarity': 'H',
                 'symbol_rate_ksps': 27500, 'fec': '3/4', 'standard': 'DVB-S2', 'channel': 'Whole Row',
                 'country': 'Italy', 'encryption': 'Clear'},
                {'position': '13.0E', 'satellite': 'Hot Bird 13F', 'frequency_mhz': 11300.0, 'polarity': 'V',
                 'channel': 'No Fec Row', 'country': 'Italy'}],
                'our_channels': [{'channel_id': 'noteonly', 'channel_ar': 'Note Only',
                                  'note': 'no satellite entry (app-only platform)'}]}, f)
        with open(os.path.join(self.root, 'channel_sat_map.json'), 'w', encoding='utf-8') as f:
            json.dump({'channels': [{'id': 'maprow', 'name': 'Map Row', 'country': 'Spain', 'satellites': [
                {'satellite': 'Astra 1P', 'position': '19.2E', 'frequency_mhz': 10817.5, 'polarity': 'V'}]}]}, f)
        with open(os.path.join(self.root, 'frequencies.json'), 'w', encoding='utf-8') as f:
            json.dump({'rows': [{'sat': 'Hellas Sat 39E', 'name': 'Freq Row', 'freq': '12251', 'pol': 'V',
                                 'sr': '30000'}]}, f)

    def doc(self, channel_id='wholerow', name='Whole Row'):
        return {'channels': [{'channel_id': channel_id, 'channel_ar': name, 'aliases_ar': [], 'satellites': []}],
                'counts': {}}

    def test_a_whole_directory_entry_is_taken(self):
        d = self.doc()
        report = row_script.fill_from_the_feeds(d, 'wholerow', root=self.root)
        self.assertEqual(report['lines'], 1)
        line = d['channels'][0]['satellites'][0]
        self.assertEqual(line['fec'], '3/4')
        self.assertEqual(line['system'], 'DVB-S2')
        self.assertEqual(line['symbol_rate'], 27500)
        self.assertIn('directory', line['sources'][0])

    def test_a_directory_entry_without_fec_is_not_used(self):
        report = row_script.fill_from_the_feeds(self.doc('nofec', 'No Fec Row'), 'nofec', root=self.root)
        self.assertEqual(report['lines'], 0)

    def test_the_map_alone_cannot_carry_a_line_and_says_what_it_lacks(self):
        report = row_script.fill_from_the_feeds(self.doc('maprow', 'Map Row'), 'maprow', root=self.root)
        self.assertEqual(report['lines'], 0)
        self.assertIn('channel_sat_map.json', report['line_absent'])
        self.assertIn('no FEC', report['line_absent'])

    def test_frequencies_alone_cannot_carry_a_line(self):
        report = row_script.fill_from_the_feeds(self.doc('freqrow', 'Freq Row'), 'freqrow', root=self.root)
        self.assertEqual(report['lines'], 0)
        self.assertIn('frequencies.json', report['line_absent'])

    def test_a_row_that_already_carries_a_line_is_refused(self):
        d = self.doc()
        row_script.fill_from_the_feeds(d, 'wholerow', root=self.root)
        with self.assertRaises(ValueError):
            row_script.fill_from_the_feeds(d, 'wholerow', root=self.root)

    def test_absence_is_never_recorded_over_a_line(self):
        d = self.doc()
        row_script.fill_from_the_feeds(d, 'wholerow', root=self.root)
        with self.assertRaises(ValueError):
            row_script.record_line_absent(d, 'wholerow', 'because')


class ThePartialLine(unittest.TestCase):
    def doc(self, line):
        return {'channels': [{'channel_id': 'row', 'channel_ar': 'Row', 'aliases_ar': [], 'satellites': [line]}],
                'counts': {}}

    def partial(self):
        return {'satellite': 'Astra 1P', 'position': '19.2E', 'frequency': 10817.5, 'polarity': 'V',
                'sources': ['channel_sat_map.json'], 'status': 'recorded', 'verified_in_round': False}

    def whole(self):
        return {'satellite': 'Hot Bird 13F', 'position': '13.0E', 'frequency': 11200.0, 'polarity': 'H',
                'symbol_rate': 27500, 'fec': '3/4', 'system': 'DVB-S2', 'encryption': 'Clear',
                'sources': ['directory'], 'status': 'recorded', 'verified_in_round': False}

    def test_a_partial_line_is_taken_off_and_the_reason_recorded(self):
        d = self.doc(self.partial())
        report = row_script.drop_a_partial_line(d, 'row', 'no FEC and no system in the source')
        self.assertEqual(report['lines'], 0)
        self.assertEqual(d['channels'][0]['satellites'], [])
        self.assertIn('no FEC', d['channels'][0]['line_absent']['why'])

    def test_a_whole_line_is_never_dropped(self):
        with self.assertRaises(ValueError):
            row_script.drop_a_partial_line(self.doc(self.whole()), 'row', 'because')

    def test_a_row_that_keeps_line_not_recorded_keeps_it(self):
        d = self.doc(self.partial())
        d['channels'][0]['line_not_recorded'] = 'taken off display'
        row_script.drop_a_partial_line(d, 'row', 'no FEC')
        self.assertNotIn('line_absent', d['channels'][0])
        self.assertEqual(d['channels'][0]['line_not_recorded'], 'taken off display')


if __name__ == '__main__':
    unittest.main()


class TheNameMatch(unittest.TestCase):
    """The directory writes `beIN Sports Xtra 8` where the registry says `beIN Xtra 8`, and a diacritic is a letter."""

    def test_a_naming_variant_matches_the_same_channel(self):
        self.assertEqual(row_script._tokens('beIN Xtra 8'), row_script._tokens('beIN Sports Xtra 8'))
        self.assertEqual(row_script._tokens('DAZN 1'), row_script._tokens('DAZN 1 HD'))

    def test_a_letter_with_a_diacritic_does_not_collapse_to_a_suffix(self):
        self.assertNotEqual(row_script._tokens('Å TV 1'), row_script._tokens('TV 1'))

    def test_a_directory_beam_number_is_not_a_different_spacecraft(self):
        self.assertEqual(row_script._canonical_satellite("Es'hail 2 8", ["Es'hail-2", 'Nilesat 201']), "Es'hail-2")
        self.assertEqual(row_script._canonical_satellite('Eutelsat 8 West B 7', ['Eutelsat 8 West B']),
                         'Eutelsat 8 West B')

    def test_two_directory_channels_matching_one_name_is_not_resolved(self):
        import tempfile
        root = tempfile.mkdtemp()
        os.makedirs(os.path.join(root, 'pipeline'))
        with open(os.path.join(root, 'pipeline', 'kingofsat_channels.json'), 'w', encoding='utf-8') as f:
            json.dump({'directory': [
                {'channel': 'TV 1', 'satellite': 'Türksat 4A', 'position': '42.0E', 'frequency_mhz': 11996.4,
                 'polarity': 'V', 'symbol_rate_ksps': 27500, 'fec': '3/4', 'standard': 'DVB-S2'},
                {'channel': 'TV 1 HD', 'satellite': 'Türksat 4A', 'position': '42.0E', 'frequency_mhz': 12000.0,
                 'polarity': 'V', 'symbol_rate_ksps': 27500, 'fec': '3/4', 'standard': 'DVB-S2'},
                {'channel': 'Match 4', 'satellite': 'Nilesat 201', 'position': '7.0W', 'frequency_mhz': 11958.0,
                 'polarity': 'V', 'symbol_rate_ksps': 27500, 'fec': '2/3', 'standard': 'DVB-S2'}]}, f)
        # `TV 1` and `TV 1 HD` are one channel (the HD spelling is not a different one), so they group together.
        lines, matched = row_script.lines_from_the_directory('TV 1', [], root=root)
        self.assertEqual(len(lines), 2)
        self.assertEqual(matched, 'TV 1')
        # two different groups answering to the names this row carries is the ambiguity, and it is not resolved.
        lines2, _matched2 = row_script.lines_from_the_directory('TV 1', ['Match 4'], root=root)
        self.assertEqual(lines2, [])
