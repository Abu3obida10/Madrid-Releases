import glob, json, os, sys, unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_sat_data as B


def raw():
    out = {}
    for p in sorted(glob.glob(os.path.join(ROOT, 'sat_raw', '*.json'))):
        cap = json.load(open(p, encoding='utf8'))
        out[cap['position']] = cap
    return out


class HeaderParse(unittest.TestCase):
    def test_full_header(self):
        f = B.parse_header('26.0°E Es\'hail 2 5 10810.00 H - Eshail2 DVB-S2 8PSK 27500 2/3 2026-12-05', ["Es'hail 2", 'Badr 8'])
        self.assertEqual(f['satellite'], "Es'hail 2")
        self.assertEqual(f['frequency_mhz'], 10810.0)
        self.assertEqual(f['polarity'], 'H')
        self.assertEqual(f['symbol_rate_ksps'], 27500)
        self.assertEqual(f['fec'], '2/3')
        self.assertEqual(f['standard'], 'DVB-S2')
        self.assertEqual(f['modulation'], '8PSK')
        self.assertEqual(f['updated'], '2026-12-05')

    def test_header_without_channel_count(self):
        f = B.parse_header("26.0°E Es'hail 2 11390V - Eshail2 DVB-S2 8PSK 27500 2/3 2026-12-05", ["Es'hail 2"])
        self.assertEqual(f['frequency_mhz'], 11390.0)
        self.assertEqual(f['polarity'], 'V')
        self.assertEqual(f['symbol_rate_ksps'], 27500)
        self.assertIsNone(f['service_count'])

    def test_glued_c_band_header(self):
        f = B.parse_header('8.0°W Eutelsat 8 West B 3 3832.00 L4CCDVB-S28PSK75822/3', ['Eutelsat 8 West B'])
        self.assertEqual(f['frequency_mhz'], 3832.0)
        self.assertEqual(f['polarity'], 'L')
        self.assertEqual(f['standard'], 'DVB-S2')
        self.assertEqual(f['symbol_rate_ksps'], 7582)
        self.assertEqual(f['fec'], '2/3')

    def test_satellite_name_with_digit_is_not_eaten(self):
        f = B.parse_header('26.0°E Badr 8 600 11727.00 H MENA DVB-S2 8PSK 27500 5/6 2026-12-05', ['Badr 8'])
        self.assertEqual(f['satellite'], 'Badr 8')
        self.assertEqual(f['frequency_mhz'], 11727.0)


class Keys(unittest.TestCase):
    def test_quality_marker_anywhere(self):
        self.assertEqual(B.name_key('Al Kass HD Two'), B.name_key('Alkass Two'))
        self.assertEqual(B.name_key('BeIN Sport 1 HD'), B.name_key('beIN Sports 1 HD'))
        self.assertNotEqual(B.name_key('beIN Sports 1 HD'), B.name_key('beIN Sports 2 HD'))


class Layer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mob = json.load(open(os.path.join(ROOT, 'mobile_channels.json'), encoding='utf8'))
        cls.sats, cls.freqs, cls.map, cls.cov = B.build(raw(), '2026-12-06T00:00:00Z')
        B.validate(cls.sats, cls.freqs, cls.map, cls.mob)
        cls.ch = {c['id']: c for c in cls.map['channels']}

    def test_every_transponder_carries_its_source(self):
        # The date a row carries is the date its own page was read, never a date typed in by hand: each capture's
        # fetched_at decides it, and positions captured on different days keep their different dates.
        read_on = {c['source_url']: (c.get('fetched_at') or '')[:10] for c in raw().values()}
        for t in self.freqs['transponders']:
            # A capture row names its KingOfSat position page. A row merged from pipeline/sat_verified_extra.json
            # comes from another source and must name that source, so every row still says where it came from.
            kingofsat = t['source']['url'].startswith('https://en.kingofsat.net/pos-')
            named = bool(t['source'].get('name')) and t['source']['url'].startswith('https://')
            self.assertTrue(kingofsat or named, t['id'])
            if kingofsat:
                self.assertIn(t['source']['url'], read_on, t['id'])
                self.assertEqual(t['source']['verified_at'], read_on[t['source']['url']], t['id'])

    def test_no_transponder_is_written_twice(self):
        keys = [(t['satellite_id'], t['frequency_mhz'], t['polarity']) for t in self.freqs['transponders']]
        self.assertEqual(len(keys), len(set(keys)))

    def test_satellites_are_attributed_not_position_labeled(self):
        names = {s['name'] for s in self.sats['satellites']}
        for want in ('Nilesat 201', 'Nilesat 301', 'Eutelsat 7 West A', 'Badr 8', "Es'hail 2", 'Hot Bird 13F'):
            self.assertIn(want, names)

    def test_arabic_sports_channels_are_placed(self):
        for cid in ('beinsports1', 'beinsports2', 'alkasstwo', 'dubaisports1', 'nilesports', 'onsport', 'ksasports3'):
            self.assertIn(cid, self.ch, cid)
            self.assertTrue(self.ch[cid]['satellites'], cid)

    def test_bein_one_sits_on_three_positions(self):
        positions = {s['position'] for s in self.ch['beinsports1']['satellites']}
        self.assertTrue({'7.0W', '8.0W', '26.0E'} <= positions, positions)

    def test_encryption_is_carried_per_link(self):
        enc = [x['encryption'] for x in self.ch['beinsports1']['satellites']]
        self.assertTrue(any('VideoGuard' in e for e in enc), enc)
        self.assertEqual({x['encryption'].lower() for x in self.ch['dubaisports1']['satellites']}, {'clear'})

    def test_mobile_platforms_attach_by_pattern(self):
        self.assertIn('bein-connect', self.ch['beinsports1']['mobile'])
        self.assertIn('niletc', self.ch['nilesports']['mobile'])

    def test_every_channel_has_a_transponder(self):
        for c in self.map['channels']:
            self.assertTrue(c['satellites'], c['id'])

    def test_fec_is_a_ratio_or_null(self):
        for t in self.freqs['transponders']:
            if t['fec'] is not None:
                self.assertRegex(t['fec'], r'^\d/\d$', t['id'])


if __name__ == '__main__':
    unittest.main()
