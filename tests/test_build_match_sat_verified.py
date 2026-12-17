"""The alias layer is a registry: a label that drops out of one window keeps its published mapping.

Owner 2026-12-07: the same channel written in Arabic and English on one card is duplication, and the merge in
build_broadcasts finds the id through channel_alias_ar.json. When that file only listed the labels of the current
window, a Latin spelling that missed one run lost its id, the two spellings stopped merging, and the channel's
transponders vanished from match_satellite_verified.json with it.
"""
import importlib.util
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location('bsv', os.path.join(ROOT, 'scripts', 'build_match_sat_verified.py'))
bsv = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bsv)

SAT = {'satellite': "Es'hail 2", 'position': '26.0E', 'frequency_mhz': 10810.0, 'polarity': 'H',
       'encryption': 'Irdeto 2'}


def registry_channel(cid='beinsports1', name='BeIN Sport 1', kind='tv', verified=True):
    """The registry's own shape: the writer takes the id, the name, the kind and the verified transponders
    from channels_frequencies.json now, not from the hand-fed channel_sat_map.json."""
    sat = {k: v for k, v in SAT.items() if k != 'frequency_mhz'}
    sat.update({'frequency_tune_mhz': SAT['frequency_mhz'], 'verified_in_round': verified, 'status': 'confirmed'})
    return {'channel_id': cid, 'channel_ar': name, 'kind': kind, 'satellites': [sat]}


def fixtures():
    return {
        # the counter reads the centre now (2026-12-17): `seen_in_matches` counts fixtures, and a fixture list
        # that names no channel is zero matches, which is what this fixture says.
        'match_center.json': {'matches': []},
        'match_channels.json': {'matches': [{'match_key': '2026-12-06', 'broadcasts': [
            {'channel': 'بي إن سبورت 1', 'commentator_ar': None}]}]},
        'channels_frequencies.json': {'channels': [registry_channel()]},
        'channel_sat_map.json': {'channels': [{'id': 'beinsports1', 'name': 'BeIN Sport 1', 'satellites': [SAT]}]},
        'sat_frequencies.json': {'transponders': []},
        'channel_alias_ar.json': {'aliases': [
            {'app_name': 'beIN SPORTS 1', 'seen_in_matches': 2, 'channel_kind': 'tv', 'channel_id': 'beinsports1',
             'channel_name': 'BeIN Sport 1', 'status': 'mapped', 'method': 'name rule', 'satellites': [SAT]},
            {'app_name': 'قناة مهجورة', 'seen_in_matches': 1, 'channel_kind': None, 'channel_id': None,
             'status': 'unresolved', 'method': None, 'candidates': []}]},
    }


def build_with(fix):
    orig = bsv.load
    bsv.load = lambda n: fix[n]
    try:
        return bsv.build()
    finally:
        bsv.load = orig


class CarriedForward(unittest.TestCase):
    def test_label_absent_from_window_keeps_its_id_and_transponders(self):
        alias, _ = build_with(fixtures())
        by = {a['app_name']: a for a in alias['aliases']}
        self.assertIn('beIN SPORTS 1', by)
        self.assertEqual(by['beIN SPORTS 1']['channel_id'], 'beinsports1')
        self.assertEqual(by['beIN SPORTS 1']['seen_in_matches'], 0)
        self.assertEqual(by['beIN SPORTS 1']['satellites'][0]['frequency_mhz'], 10810.0)
        self.assertEqual(alias['coverage']['carried_forward'], 1)

    def test_the_two_spellings_share_one_id(self):
        alias, _ = build_with(fixtures())
        by = {a['app_name']: a for a in alias['aliases']}
        self.assertEqual(by['بي إن سبورت 1']['channel_id'], by['beIN SPORTS 1']['channel_id'])

    def test_a_dropped_label_with_no_id_is_not_kept(self):
        alias, _ = build_with(fixtures())
        self.assertNotIn('قناة مهجورة', [a['app_name'] for a in alias['aliases']])

    def test_a_carried_id_that_no_longer_exists_is_dropped(self):
        fix = fixtures()
        fix['channels_frequencies.json'] = {'channels': [registry_channel('other', 'Other')]}
        alias, _ = build_with(fix)
        self.assertNotIn('beIN SPORTS 1', [a['app_name'] for a in alias['aliases']])



class TheStampIsTheBuildTime(unittest.TestCase):
    """The date was frozen at 2026-12-06 while the file was rebuilt for days. A reader that dates its evidence
    by generated_at could not tell a fresh table from a three-day-old one - and the rule is that every read of a
    published file carries its own generated_at, so a frozen one makes the file undatable."""

    def test_the_alias_file_is_stamped_when_it_is_built(self):
        import datetime as dt
        alias, _ = build_with(fixtures())
        stamp = alias['generated_at']
        self.assertRegex(stamp, r'^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$')
        got = dt.datetime.strptime(stamp, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=dt.timezone.utc)
        age = (dt.datetime.now(dt.timezone.utc) - got).total_seconds()
        self.assertLess(abs(age), 120, 'generated_at is not the build time: %s' % stamp)

    def test_the_document_names_the_inputs_the_builder_reads(self):
        _, match_doc = build_with(fixtures())
        self.assertIn('channels_frequencies.json', match_doc['source'].values())

if __name__ == '__main__':
    unittest.main()
