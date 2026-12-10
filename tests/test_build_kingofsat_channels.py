"""The kingofsat directory reader: parse, and confirm only what the page really shows.

Owner 2026-12-07: kingofsat is the channel directory; satelliweb carries no channel names. A frequency within
1 MHz is the same frequency, and 7.3W and 7.0W are one physical position - neither is a disagreement.
"""
import importlib.util
import json
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location(
    'bkc', os.path.join(ROOT, 'scripts', 'build_kingofsat_channels.py'))
bkc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bkc)

HTML = '''
<table>
<tr><th>Pos</th><th>Satellite</th><th>Frequency</th><th>Pol</th><th>Txp</th><th>Coverage area</th><th>Standard</th><th>Modulation</th><th>SR</th><th>FEC</th></tr>
<tr><td>26.0&deg;E</td><td>Es'hail 2 5</td><td>10810.00 H</td><td>5</td><td>BSS</td><td>DVB-S2</td><td>8PSK</td><td>27500</td><td>2/3</td></tr>
<tr><td></td><td>Name</td><td>Country</td><td>Category</td><td>Packages</td><td>Encryption</td><td>SID</td><td>VPID</td><td>Audio</td></tr>
<tr><td></td><td>beIN Sports 1 HD</td><td>Qatar</td><td>Sport</td><td>beIN</td><td>Irdeto 2</td><td>1</td><td>101</td><td>1101</td></tr>
<tr><td>26.0&deg;E</td><td>Es'hail 2 8</td><td>11012.80 H</td><td>8</td><td>BSS</td><td>DVB-S2</td><td>8PSK</td><td>27500</td><td>2/3</td></tr>
<tr><td></td><td>Alkass Five HD</td><td>Kuwait</td><td>Sport</td><td>Alkass</td><td>Clear</td><td>1</td><td>101</td><td>1101</td></tr>
<tr><td>7.0&deg;W</td><td>Eutelsat 7 West A 11</td><td>12245.20 V</td><td>11</td><td>BSS</td><td>DVB-S2</td><td>8PSK</td><td>27500</td><td>2/3</td></tr>
<tr><td></td><td>Thmanayh.1</td><td>Saudi Arabia</td><td>Sport</td><td>Thmanyah</td><td>Clear</td><td>1</td><td>101</td><td>1101</td></tr>
</table>
'''


def ours(**kw):
    ch = {'channel_id': 'beinsports1', 'channel_ar': 'بي إن سبورت 1', 'ledger_name': 'beIN Sports MENA 1',
          'satellites': [{'satellite': "Es'hail-2", 'position': '26.0E', 'frequency_mhz': 10810,
                          'polarity': 'H', 'symbol_rate_ksps': 27500, 'fec': '2/3'}]}
    ch.update(kw)
    return ch


class Parse(unittest.TestCase):
    def test_the_transponder_carries_down_to_its_channels(self):
        rows = bkc.parse(HTML)
        self.assertEqual(len(rows), 3)
        first = rows[0]
        self.assertEqual((first['channel'], first['frequency_mhz'], first['polarity'], first['symbol_rate_ksps'],
                          first['fec'], first['position']), ('beIN Sports 1 HD', 10810.0, 'H', 27500, '2/3', '26.0E'))

    def test_one_position_written_two_ways_is_one_position(self):
        self.assertEqual(bkc.pos_key('7.3W'), bkc.pos_key('7.0W'))
        self.assertEqual(bkc.pos_key('26.0&deg;E'), '26.0E')

    def test_one_channel_spelled_two_ways_is_one_channel(self):
        self.assertEqual(bkc.norm_name('beIN Sports MENA 1'), bkc.norm_name('beIN Sports 1 HD'))
        self.assertEqual(bkc.norm_name('Alkass 5'), bkc.norm_name('Alkass Five HD'))
        self.assertEqual(bkc.norm_name('Thmanyah.1'), bkc.norm_name('Thmanayh.1'))


class Confirm(unittest.TestCase):
    def setUp(self):
        self.dir = bkc.parse(HTML)

    def test_within_one_megahertz_is_the_same_frequency(self):
        # 11013 here, 11012.80 on the page: the same transponder, never a disagreement
        ch = ours(ledger_name='Alkass 5', satellites=[{'position': '26.0E', 'frequency_mhz': 11013, 'polarity': 'H'}])
        _, good, bad, _ = bkc.confirmed(ch, self.dir)
        self.assertEqual((len(good), len(bad)), (1, 0))

    def test_two_megahertz_off_is_not_confirmed(self):
        ch = ours(satellites=[{'position': '26.0E', 'frequency_mhz': 10812, 'polarity': 'H'}])
        _, good, bad, _ = bkc.confirmed(ch, self.dir)
        self.assertEqual((len(good), len(bad)), (0, 1))

    def test_the_wrong_polarity_is_not_confirmed(self):
        ch = ours(satellites=[{'position': '26.0E', 'frequency_mhz': 10810, 'polarity': 'V'}])
        self.assertEqual(len(bkc.confirmed(ch, self.dir)[2]), 1)

    def test_a_channel_confirms_only_when_every_entry_does(self):
        ch = ours(satellites=[{'position': '26.0E', 'frequency_mhz': 10810, 'polarity': 'H'},
                              {'position': '8.0W', 'frequency_mhz': 11013, 'polarity': 'H'}])
        side = bkc.build(self.dir, {'channels': [ch]})
        self.assertEqual(side['our_channels'][0]['source_count'], 1)
        self.assertEqual(side['counts']['confirmed'], 0)
        self.assertEqual(len(side['unconfirmed']), 1)

    def test_a_fully_confirmed_channel_is_two_sources(self):
        side = bkc.build(self.dir, {'channels': [ours()]})
        self.assertEqual(side['our_channels'][0]['source_count'], 2)
        self.assertEqual(side['counts']['confirmed'], 1)

    def test_an_app_only_platform_keeps_source_count_one(self):
        ch = {'channel_id': 'tod', 'channel_ar': 'TOD', 'satellites': []}
        side = bkc.build(self.dir, {'channels': [ch]})
        self.assertEqual(side['our_channels'][0]['source_count'], 1)


def op(channel_id='beinsports1', frequency_mhz=10810, polarity='H', position='26.0E', operator='op'):
    return {channel_id: [{'operator': operator, 'url': 'https://example.invalid/page',
                          'published': '2026-12-01', 'read_at': '2026-12-07',
                          'position': position, 'frequency_mhz': frequency_mhz, 'polarity': polarity,
                          'symbol_rate_ksps': 27500, 'fec': '2/3'}]}


class OperatorConfirmation(unittest.TestCase):
    """A broadcaster's own published transponder is a second source, under the same tolerance rule."""

    def setUp(self):
        self.dir = bkc.parse(HTML)

    def test_the_operator_page_confirms_what_the_directory_does_not(self):
        ch = ours(satellites=[{'position': '26.0E', 'frequency_mhz': 11919, 'polarity': 'H'}])
        side = bkc.build(self.dir, {'channels': [ch]}, op(frequency_mhz=11919))
        rec = side['our_channels'][0]
        self.assertEqual(rec['source_count'], 2)
        self.assertEqual(rec['entries'][0]['confirmed_by'], 'operator')
        self.assertEqual(side['counts']['confirmed_by_operator'], 1)
        self.assertEqual(side['unconfirmed'], [])

    def test_an_operator_row_off_by_more_than_one_megahertz_does_not_confirm(self):
        # 11920.5 is 1.5 MHz from 11919: the tolerance is not widened to make it agree
        ch = ours(satellites=[{'position': '26.0E', 'frequency_mhz': 11919, 'polarity': 'H'}])
        side = bkc.build(self.dir, {'channels': [ch]}, op(frequency_mhz=11920.5))
        self.assertEqual(side['our_channels'][0]['source_count'], 1)
        self.assertEqual(len(side['unconfirmed']), 1)

    def test_the_wrong_polarity_from_the_operator_does_not_confirm(self):
        ch = ours(satellites=[{'position': '26.0E', 'frequency_mhz': 11919, 'polarity': 'H'}])
        side = bkc.build(self.dir, {'channels': [ch]}, op(frequency_mhz=11919, polarity='V'))
        self.assertEqual(side['our_channels'][0]['source_count'], 1)

    def test_the_operator_confirms_only_the_channel_it_names(self):
        ch = ours(satellites=[{'position': '26.0E', 'frequency_mhz': 11919, 'polarity': 'H'}])
        side = bkc.build(self.dir, {'channels': [ch]}, op(channel_id='some-other-channel', frequency_mhz=11919))
        self.assertEqual(side['our_channels'][0]['source_count'], 1)

    def test_a_directory_row_outside_the_tolerance_is_kept_as_a_disagreement(self):
        # the real case: kingofsat lists thmanyah at 11920.2 H, the operator and our ledger say 11919 H
        directory = bkc.parse(HTML) + [{'position': '26.0E', 'satellite': 'Badr 8 8', 'frequency_mhz': 11920.2,
                                        'polarity': 'H', 'symbol_rate_ksps': 27500, 'fec': '3/4',
                                        'standard': 'DVB-S2', 'modulation': '8PSK', 'channel': 'Thmanayh.1',
                                        'country': 'undefined', 'packages': '', 'encryption': 'Clear'}]
        ch = ours(channel_id='thmanyah1', ledger_name='Thmanyah.1',
                  satellites=[{'position': '26.0E', 'frequency_mhz': 11919, 'polarity': 'H'}])
        side = bkc.build(directory, {'channels': [ch]}, op('thmanyah1', frequency_mhz=11919))
        entry = side['our_channels'][0]['entries'][0]
        self.assertEqual(entry['confirmed_by'], 'operator')
        self.assertIsNone(entry['kingofsat'])
        self.assertEqual(entry['kingofsat_outside_tolerance']['frequency_mhz'], 11920.2)
        self.assertEqual(entry['kingofsat_outside_tolerance']['delta_mhz'], 1.2)

    def test_the_served_file_carries_a_number_and_never_a_source_name(self):
        ch = ours(satellites=[{'position': '26.0E', 'frequency_mhz': 11919, 'polarity': 'H',
                               'sources': ['LyngSat Badr-8', 'Flysat Badr-8']}])
        ours_doc = {'channels': [ch], 'counts': {}}
        side = bkc.build(self.dir, ours_doc, op(frequency_mhz=11919))
        served = bkc.annotate(ours_doc, side)
        self.assertEqual(served['channels'][0]['source_count'], 2)
        self.assertEqual(served['channels'][0]['satellites'][0]['source_count'], 2)
        self.assertEqual(served['counts']['with_two_sources'], 1)
        # the line's own `sources` array is carried through unchanged - it is data the file has always held. What
        # annotate must never add is a name in place of a number: no confirmed_by, no operator page, no URL.
        blob = json.dumps(served, ensure_ascii=False)
        for word in ('operator', 'kingofsat', 'example.invalid', 'confirmed_by'):
            self.assertNotIn(word, blob)

    def test_a_lines_source_count_is_its_own_array_and_not_the_confirmation(self):
        # Owner 2026-12-07 (parent): the count used to say 2 whenever this directory confirmed the transponder, so a
        # line citing one source read 2 and a line citing three read 2 as well. It is now len(sources), and a line with
        # no array carries no count at all rather than a number nothing supports.
        confirmed_one = {'position': '26.0E', 'frequency_mhz': 11919, 'polarity': 'H', 'sources': ['KingOfSat']}
        confirmed_three = {'position': '26.0E', 'frequency_mhz': 11919, 'polarity': 'H',
                           'sources': ['dubaisports.ae', 'KingOfSat', 'tarddat.com']}
        bare = {'position': '26.0E', 'frequency_mhz': 11919, 'polarity': 'H'}
        ours_doc = {'channels': [{'channel_id': 'x', 'channel_ar': 'X', 'satellites': [confirmed_one, confirmed_three, bare]}],
                    'counts': {}}
        side = bkc.build(self.dir, ours_doc, op(frequency_mhz=11919))
        served = bkc.annotate(ours_doc, side)
        lines = served['channels'][0]['satellites']
        self.assertEqual([ln.get('source_count') for ln in lines], [1, 3, None])


class AChannelWithNoLine(unittest.TestCase):
    """A channel this directory holds no record for carries no source_count, not a 1.

    the five channels added that day (beIN Xtra 4-7, beIN Sports 2 English) are app-only
    rows with no transponder line, and the annotator handed each of them source_count 1 - a number nothing supports,
    the same defect as a state with no read behind it. The lines already followed the rule; now the channel does.
    """

    def test_a_channel_with_no_record_carries_no_source_count(self):
        ours_doc = {'channels': [{'channel_id': 'beinsportsxtra4', 'channel_ar': 'بي إن سبورت إكسترا 4',
                                  'satellites': []}], 'counts': {}}
        served = bkc.annotate(ours_doc, {'our_channels': []})
        self.assertNotIn('source_count', served['channels'][0])
        self.assertNotEqual(served['channels'][0].get('source_count'), 1)

    def test_a_stale_one_on_a_row_with_no_line_is_removed(self):
        ours_doc = {'channels': [{'channel_id': 'mbc', 'channel_ar': 'إم بي سي', 'source_count': 1,
                                  'satellites': []}], 'counts': {}}
        served = bkc.annotate(ours_doc, {'our_channels': []})
        self.assertNotIn('source_count', served['channels'][0])

    def test_a_channel_the_directory_holds_keeps_its_own_count(self):
        ours_doc = {'channels': [{'channel_id': 'x', 'channel_ar': 'X', 'satellites': []}], 'counts': {}}
        served = bkc.annotate(ours_doc, {'our_channels': [{'channel_id': 'x', 'source_count': 2, 'entries': []}]})
        self.assertEqual(served['channels'][0]['source_count'], 2)
        self.assertEqual(served['counts']['with_two_sources'], 1)

    def test_a_channel_with_a_line_the_directory_does_not_confirm_still_says_one(self):
        # 39 rows in the book are like this: they carry a line, this directory holds no record for them, and 1 is the
        # fact the field already stated. Only a row with no line and no record loses it.
        ours_doc = {'channels': [{'channel_id': 'beinsportsxtra1', 'channel_ar': 'بي إن سبورت إكسترا 1',
                                  'satellites': [{'position': '26.0E', 'frequency': 10810.0}]}], 'counts': {}}
        served = bkc.annotate(ours_doc, {'our_channels': []})
        self.assertEqual(served['channels'][0]['source_count'], 1)


class FrequencyKeyShape(unittest.TestCase):
    """A satellite entry's frequency lives under one of two keys, and a null one must never raise.

    Owner 2026-12-07: 100 entries in the served registry carry `frequency` and leave `frequency_mhz` explicitly
    null. The builder read only `frequency_mhz` inside operator_hit(), so the moment the C6 operator sources gave
    beIN an operator row to compare against, the hourly lane died with
    `TypeError: float() argument must be a string or a real number, not 'NoneType'` on every run. A crash on a
    null field comes back as soon as someone adds a source, so the shape is pinned here.
    """

    def setUp(self):
        self.dir = bkc.parse(HTML)

    def test_either_key_reads_the_same_frequency(self):
        self.assertEqual(bkc.freq_mhz({'frequency_mhz': 10810}), 10810.0)
        self.assertEqual(bkc.freq_mhz({'frequency_mhz': None, 'frequency': 10810}), 10810.0)
        self.assertEqual(bkc.freq_mhz({'frequency': '11919'}), 11919.0)
        self.assertIsNone(bkc.freq_mhz({'frequency_mhz': None}))
        self.assertIsNone(bkc.freq_mhz(None))

    def test_an_unknown_frequency_never_counts_as_a_match(self):
        self.assertTrue(bkc.within_tolerance({'frequency_mhz': 11919}, {'frequency': 11919.5}))
        self.assertFalse(bkc.within_tolerance({'frequency_mhz': None}, {'frequency': 11919}))
        self.assertFalse(bkc.within_tolerance({'frequency_mhz': 11919}, {'frequency_mhz': None}))
        self.assertFalse(bkc.within_tolerance(None, None))

    def test_the_operator_confirms_a_channel_whose_frequency_is_under_the_other_key(self):
        # the real crash: the channel side carries `frequency`, the operator side carries `frequency_mhz`
        ch = ours(satellites=[{'position': '26.0E', 'frequency_mhz': None, 'frequency': 11919, 'polarity': 'H'}])
        side = bkc.build(self.dir, {'channels': [ch]}, op(frequency_mhz=11919))
        self.assertEqual(side['our_channels'][0]['source_count'], 2)
        self.assertEqual(side['our_channels'][0]['entries'][0]['confirmed_by'], 'operator')

    def test_an_operator_row_with_no_frequency_is_skipped_not_raised(self):
        ch = ours(satellites=[{'position': '26.0E', 'frequency_mhz': 11919, 'polarity': 'H'}])
        side = bkc.build(self.dir, {'channels': [ch]}, op(frequency_mhz=None))
        self.assertEqual(side['our_channels'][0]['source_count'], 1)

    def test_every_satellite_entry_in_the_served_registry_yields_a_number(self):
        """The data guard behind the three tests above: if an entry ever arrives with no readable frequency, this
        names it instead of letting the lane crash on it at 12:23."""
        rows = json.load(open(os.path.join(ROOT, 'channels_frequencies.json'), encoding='utf-8'))['channels']
        unknown = [(c.get('channel_id'), s.get('position'), s.get('polarity'))
                   for c in rows for s in (c.get('satellites') or []) if bkc.freq_mhz(s) is None]
        self.assertEqual(unknown, [])


if __name__ == '__main__':
    unittest.main()
