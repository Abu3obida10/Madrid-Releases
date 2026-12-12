"""The drafted channels[] array: one entry per provable broadcaster, each with its transponders.

Owner 2026-12-07: shape A behind a flag. The three legacy fields stay untouched, nothing is invented, and the
published file is the floor - a row never loses a broadcaster, an entry never loses its transponder.
"""
import importlib.util
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location('bmc', os.path.join(ROOT, 'scripts', 'build_match_center.py'))
bmc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bmc)

SAT = {'Es\'hail-2': '26.0E'}


def row(**kw):
    r = {'match_key': '2027-01-07|20:00|manchester-united|newcastle-united', 'date': '2027-01-07',
         'home_ar': 'مان يونايتد', 'away_ar': 'نيوكاسل', 'channel_primary': 'بي إن سبورت 2'}
    r.update(kw)
    return r


def freq_index():
    return {bmc.norm('بي إن سبورت 2'): {'channel_id': 'beinsports2', 'kind': 'tv', 'platform': None,
                                       'app_only': False,
                                        'satellites': [{'satellite': "Es'hail-2", 'position': '26.0E',
                                                        'frequency_mhz': 10810, 'polarity': 'H'},
                                                       {'satellite': 'Eutelsat 8 West B', 'position': '8.0W',
                                                        'frequency_mhz': 11013, 'polarity': 'H'}]}}


def sat_layer(broadcasts):
    k = bmc.ident('2027-01-07', 'مان يونايتد', 'نيوكاسل')
    return {k: broadcasts}


class Build(unittest.TestCase):
    def test_one_entry_per_broadcaster_with_every_transponder(self):
        out = bmc.channels_for(row(), sat_layer([{'channel': 'بي إن سبورت 2', 'channel_id': 'beinsports2',
                                                  'channel_kind': 'tv', 'commentator_ar': 'حسن العيدروس'}]),
                               freq_index())
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]['name'], 'بي إن سبورت 2')
        self.assertEqual([s['position'] for s in out[0]['satellites']], ['26.0E', '8.0W'])
        self.assertEqual(out[0]['commentator_ar'], 'حسن العيدروس')

    def test_two_broadcasters_are_two_entries(self):
        out = bmc.channels_for(row(), sat_layer([{'channel': 'بي إن سبورت 2'},
                                                 {'channel': 'الكأس 6'}]), freq_index())
        self.assertEqual([e['name'] for e in out], ['بي إن سبورت 2', 'الكأس 6'])

    def test_a_broadcast_with_no_channel_name_is_not_an_entry(self):
        self.assertEqual(bmc.channels_for(row(channel_primary=None), sat_layer([{'commentator_ar': 'x'},
                                                                               {'channel': '  '}]), {}), [])

    def test_a_channel_with_no_transponder_keeps_the_channel_and_no_satellite(self):
        out = bmc.channels_for(row(channel_primary=None), sat_layer([{'channel': 'تطبيق ثمانية'}]), {})
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]['satellites'], [])

    def test_the_layers_own_transponder_is_used_when_the_frequency_file_has_none(self):
        out = bmc.channels_for(row(), sat_layer([{'channel': 'قناة جديدة', 'satellite': 'Badr 8',
                                                  'position': '26.0E', 'frequency_mhz': 12000,
                                                  'polarity': 'V', 'encryption': 'Clear'}]), {})
        self.assertEqual(out[0]['satellites'][0]['frequency_mhz'], 12000)

    def test_a_row_the_layer_does_not_know_keeps_its_channel_with_its_transponders(self):
        out = bmc.channels_for(row(away_ar='فريق آخر'), sat_layer([{'channel': 'بي إن سبورت 2'}]), freq_index())
        self.assertEqual([e['name'] for e in out], ['بي إن سبورت 2'])
        self.assertEqual([s['position'] for s in out[0]['satellites']], ['26.0E', '8.0W'])

    def test_a_row_channel_nobody_can_place_keeps_the_channel_and_no_satellite(self):
        out = bmc.channels_for(row(away_ar='فريق آخر', channel_primary='منصة شاشا'), {}, {})
        self.assertEqual([(e['name'], e['satellites']) for e in out], [('منصة شاشا', [])])

    def test_a_row_with_no_channel_and_no_layer_gets_nothing(self):
        self.assertEqual(bmc.channels_for(row(channel_primary=None), {}, {}), [])

    def test_the_alt_and_others_join_the_array_after_the_primary(self):
        out = bmc.channels_for(row(channel_alt='TIME Sport (free terrestrial, Egypt)',
                                   channel_others=['الكأس 6']), {}, {})
        self.assertEqual([e['name'] for e in out], ['بي إن سبورت 2', 'TIME Sport', 'الكأس 6'])
        self.assertTrue(all(e['satellites'] == [] for e in out))
        # Owner 2026-12-07: the English descriptor is not part of the name, but it is not lost either.
        self.assertEqual(out[1].get('descriptor'), 'free terrestrial, Egypt')

    def test_an_english_descriptor_is_split_off_the_name(self):
        self.assertEqual(bmc.channel_brand('TIME Sport (free terrestrial, Egypt)'),
                         ('TIME Sport', 'free terrestrial, Egypt'))
        self.assertEqual(bmc.channel_brand('TIME Sport'), ('TIME Sport', None))

    def test_an_arabic_parenthetical_is_part_of_the_name(self):
        # الوطنية (بث أرضي) is its own terrestrial feed in the registry, beside الوطنية 1 and الوطنية 2.
        self.assertEqual(bmc.channel_brand('الوطنية (بث أرضي)'), ('الوطنية (بث أرضي)', None))

    def test_a_published_row_carries_the_brand_and_keeps_the_descriptor(self):
        rec = {'channel_ar': 'TIME Sport (free terrestrial, Egypt)',
               'channel_primary': 'بي إن سبورت 3',
               'channel_alt': 'TIME Sport (free terrestrial, Egypt)', 'channel_others': []}
        bmc.strip_channel_descriptors(rec)
        self.assertEqual(rec['channel_alt'], 'TIME Sport')
        self.assertEqual(rec['channel_ar'], 'TIME Sport')
        self.assertEqual(rec['channel_descriptors'], {'TIME Sport': 'free terrestrial, Egypt'})
        rec2 = {'channel_primary': 'بي إن سبورت 3', 'channel_alt': 'الوطنية (بث أرضي)', 'channel_others': []}
        bmc.strip_channel_descriptors(rec2)
        self.assertEqual(rec2['channel_alt'], 'الوطنية (بث أرضي)')
        self.assertNotIn('channel_descriptors', rec2)

    def test_the_same_channel_from_both_sides_is_one_entry(self):
        out = bmc.channels_for(row(), sat_layer([{'channel': 'بي إن سبورت 2'}]), freq_index())
        self.assertEqual(len(out), 1)

    def test_the_commentator_rides_the_primary_only(self):
        out = bmc.channels_for(row(channel_alt='TIME Sport', commentator_ar='حسن'), {}, {})
        self.assertEqual([e['commentator_ar'] for e in out], ['حسن', None])

    def test_a_platform_carries_the_service_name_and_no_frequency(self):
        idx = freq_index()
        idx[bmc.norm('MBC شاهد | رياضة')] = {'channel_id': 'shahid', 'kind': 'app', 'platform': 'شاهد',
                                            'app_only': True, 'satellites': []}
        out = bmc.channels_for(row(channel_primary='MBC شاهد | رياضة'), {}, idx)
        self.assertEqual((out[0]['kind'], out[0]['platform'], out[0]['satellites']), ('app', 'شاهد', []))

    def test_a_terrestrial_channel_carries_no_frequency(self):
        idx = freq_index()
        idx[bmc.norm('TIME Sport (free terrestrial, Egypt)')] = {'channel_id': 'time-sport',
                                                                 'kind': 'terrestrial', 'platform': None,
                                                                 'app_only': False, 'satellites': []}
        out = bmc.channels_for(row(channel_primary='TIME Sport (free terrestrial, Egypt)'), {}, idx)
        self.assertEqual((out[0]['kind'], out[0]['satellites']), ('terrestrial', []))

    def test_the_platform_comes_from_the_registry_when_the_layer_gives_none(self):
        idx = freq_index()
        idx[bmc.norm('تطبيق ثمانية')] = {'channel_id': 'thmanyahapp', 'kind': 'app', 'platform': 'ثمانية',
                                         'app_only': True, 'satellites': []}
        out = bmc.channels_for(row(channel_primary=None),
                               sat_layer([{'channel': 'تطبيق ثمانية'}]), idx)
        self.assertEqual((out[0]['kind'], out[0]['platform']), ('app', 'ثمانية'))


class Guard(unittest.TestCase):
    def setUp(self):
        self.prev = [dict(row(), channels=[{'name': 'بي إن سبورت 2', 'satellites': [{'position': '26.0E'}]},
                                           {'name': 'الكأس 6', 'satellites': []}])]

    def test_a_row_that_keeps_its_broadcasters_passes(self):
        bmc.guard_channels_array([dict(row(), channels=[{'name': 'بي إن سبورت 2', 'satellites': [{'position': '26.0E'}]},
                                                          {'name': 'الكأس 6', 'satellites': []}])], self.prev)

    def test_a_dropped_broadcaster_is_refused(self):
        # 2026-12-12 (parent 18:00): the rule is right, the reach was wrong. One row of 806 raised and stopped the
        # whole centre, and with it the kickoff repair and everything behind it. The row now keeps the array it
        # published, the disagreement is recorded with both counts, and the build goes on.
        out = [dict(row(), channels=[{'name': 'بي إن سبورت 2', 'satellites': [{'position': '26.0E'}]}])]
        conflicts = bmc.guard_channels_array(out, self.prev)
        self.assertEqual(len(conflicts), 1)
        self.assertEqual(conflicts[0]['kind'], 'fewer_broadcasters')
        self.assertEqual(conflicts[0]['published'], len(self.prev[0]['channels']))
        self.assertEqual(conflicts[0]['read_this_cycle'], 1)
        self.assertEqual(out[0]['channels'], self.prev[0]['channels'])

    def test_a_transponder_that_disappears_is_carried_not_dropped(self):
        # 2026-12-12 (parent): "مفيش حاجة تتشال - الحالة تتكتب". This used to raise and stop the centre build.
        # The row keeps the transponder with the time it was last read and says it is not listed now.
        self.prev[0]['read_at_utc'] = '2026-12-11T16:00:00Z'
        out = [dict(row(), channels=[{'name': 'بي إن سبورت 2', 'satellites': []},
                                     {'name': 'الكأس 6', 'satellites': []}])]
        bmc.guard_channels_array(out, self.prev)
        sats = out[0]['channels'][0]['satellites']
        self.assertEqual(1, len(sats))
        self.assertEqual('not_listed', sats[0]['state'])
        self.assertEqual('26.0E', sats[0]['position'])
        self.assertEqual('2026-12-11T16:00:00Z', sats[0]['last_seen'])

    def test_a_row_that_had_no_array_is_not_constrained(self):
        bmc.guard_channels_array([dict(row(), channels=[])], [dict(row())])

    def test_losing_one_of_two_transponders_keeps_both_on_the_row(self):
        prev = [dict(row(), read_at_utc='2026-12-11T15:00:00Z',
                     channels=[{'name': 'بي إن سبورت 2', 'satellites': [
                         {'position': '26.0E', 'polarity': 'H', 'frequency_mhz': 10810},
                         {'position': '8.0W', 'polarity': 'H', 'frequency_mhz': 11013}]}])]
        out = [dict(row(), channels=[{'name': 'بي إن سبورت 2', 'satellites': [
            {'position': '26.0E', 'polarity': 'H', 'frequency_mhz': 10810}]}])]
        bmc.guard_channels_array(out, prev)
        sats = out[0]['channels'][0]['satellites']
        self.assertEqual(2, len(sats))
        kept = [t for t in sats if t.get('state') == 'not_listed']
        self.assertEqual(1, len(kept))
        self.assertEqual(11013, kept[0]['frequency_mhz'])
        self.assertEqual('2026-12-11T15:00:00Z', kept[0]['last_seen'])
        self.assertEqual([], [t for t in sats if t.get('state') is None and t['frequency_mhz'] != 10810])

    def test_the_seven_slot_spelled_two_ways_is_one_transponder(self):
        prev = [dict(row(), channels=[{'name': 'بي إن سبورت 2', 'satellites': [
            {'position': '7.0W', 'polarity': 'V', 'frequency_mhz': 12245}]}])]
        bmc.guard_channels_array([dict(row(), channels=[{'name': 'بي إن سبورت 2', 'satellites': [
            {'position': '7.3W', 'polarity': 'V', 'frequency_mhz': 12245}]}])], prev)

    def test_a_transponder_that_moves_takes_over_and_the_old_one_is_recorded(self):
        # the source states a new frequency: the row carries the new one as the channel's, and the old one beside
        # it saying what replaced it. Neither is deleted and the build does not stop.
        prev = [dict(row(), read_at_utc='2026-12-11T15:00:00Z',
                     channels=[{'name': 'بي إن سبورت 2', 'satellites': [
                         {'position': '26.0E', 'polarity': 'H', 'frequency_mhz': 10810}]}])]
        out = [dict(row(), channels=[{'name': 'بي إن سبورت 2', 'satellites': [
            {'position': '26.0E', 'polarity': 'H', 'frequency_mhz': 10850}]}])]
        bmc.guard_channels_array(out, prev)
        sats = out[0]['channels'][0]['satellites']
        self.assertEqual(2, len(sats))
        gone = [t for t in sats if t.get('state') == 'not_listed'][0]
        self.assertEqual(10810, gone['frequency_mhz'])
        self.assertEqual({'position': '26.0E', 'frequency_mhz': 10850}, gone['replaced_by'])
        self.assertEqual(10850, [t for t in sats if t.get('state') is None][0]['frequency_mhz'])

    def test_a_grown_row_passes(self):
        bmc.guard_channels_array([dict(row(), channels=[{'name': 'بي إن سبورت 2', 'satellites': [{'position': '26.0E'}]},
                                                          {'name': 'الكأس 6', 'satellites': []},
                                                          {'name': 'TIME Sport', 'satellites': []}])], self.prev)


class TheScreenGetsATuningLine(unittest.TestCase):
    """2026-12-12 (parent): the transponder on the channel row is what feeds the satellite and frequency line in
    the app, so the array ships on. The test that used to sit here asserted `CHANNELS_ARRAY is False` - a flag's
    value, not a behaviour: it broke whenever the flag moved and said "the code changed" instead of "the screen
    changed". These two measure what the screen gets.
    """

    def test_a_channel_whose_source_states_a_transponder_carries_the_tuning_line(self):
        out = bmc.channels_for(row(), sat_layer([{'channel': 'بي إن سبورت 2', 'channel_id': 'beinsports2',
                                                  'channel_kind': 'tv'}]), freq_index())
        sats = out[0]['satellites']
        self.assertTrue(sats)
        self.assertEqual(['26.0E', '8.0W'], [t['position'] for t in sats])
        self.assertEqual([10810, 11013], [t['frequency_mhz'] for t in sats])
        self.assertEqual(["Es'hail-2", 'Eutelsat 8 West B'], [t['satellite'] for t in sats])
        self.assertEqual([None, None], [t.get('state') for t in sats])   # listed now, not carried

    def test_a_channel_whose_source_states_nothing_keeps_the_last_known_frequency(self):
        prev = [dict(row(), read_at_utc='2026-12-11T15:00:00Z',
                     channels=[{'name': 'بي إن سبورت 2', 'satellites': [
                         {'satellite': "Es'hail-2", 'position': '26.0E', 'polarity': 'H',
                          'frequency_mhz': 10810}]}])]
        out = [dict(row(), channels=[{'name': 'بي إن سبورت 2', 'satellites': []}])]
        bmc.guard_channels_array(out, prev)
        sats = out[0]['channels'][0]['satellites']
        self.assertEqual(1, len(sats))
        self.assertEqual(10810, sats[0]['frequency_mhz'])
        self.assertEqual('26.0E', sats[0]['position'])
        self.assertEqual('not_listed', sats[0]['state'])
        self.assertEqual('2026-12-11T15:00:00Z', sats[0]['last_seen'])


if __name__ == '__main__':
    unittest.main()
