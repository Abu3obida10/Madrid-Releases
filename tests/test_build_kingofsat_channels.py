"""The kingofsat directory reader: parse, and confirm only what the page really shows.

Owner 2026-12-07: kingofsat is the channel directory; satelliweb carries no channel names. A frequency within
1 MHz is the same frequency, and 7.3W and 7.0W are one physical position - neither is a disagreement.
"""
import importlib.util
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


if __name__ == '__main__':
    unittest.main()
