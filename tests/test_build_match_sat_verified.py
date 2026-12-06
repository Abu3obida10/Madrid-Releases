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


def fixtures():
    return {
        'match_channels.json': {'matches': [{'match_key': '2026-12-06', 'broadcasts': [
            {'channel': 'بي إن سبورت 1', 'commentator_ar': None}]}]},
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
        fix['channel_sat_map.json'] = {'channels': [{'id': 'other', 'name': 'Other', 'satellites': [SAT]}]}
        alias, _ = build_with(fix)
        self.assertNotIn('beIN SPORTS 1', [a['app_name'] for a in alias['aliases']])


if __name__ == '__main__':
    unittest.main()
