"""The number a card prints is the number the publisher states, and a run proves it changed no stored value.

Owner 2026-12-07 (parent): the app reads channels_frequencies.json and takes the frequency as frequency_tune_mhz
with frequency_mhz as the fallback. The registry carried neither name. The tune value lived only on the 21 lines
where a transponder listing published an integer; the rest carried the two-decimal centre, and a card reading the
centre prints a frequency no receiver accepts as typed (dubaisports2: the channel states 12418 H and 12130 V, the
listings print 12417.7 and 12131.2 for the same two transponders).
"""
import json
import os
import sys
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import set_primary_lines as P  # noqa: E402

FREQ = os.path.join(ROOT, 'channels_frequencies.json')


class Rule(unittest.TestCase):
    def test_seven_west_leads_26_east(self):
        self.assertLess(P.position_rank('7.0W'), P.position_rank('7.3W'))
        self.assertLess(P.position_rank('7.3W'), P.position_rank('8.0W'))
        self.assertLess(P.position_rank('8.0W'), P.position_rank('26.0E'))
        self.assertLess(P.position_rank('26.0E'), P.position_rank('19.2E'))

    def test_inside_one_position_more_sources_then_lower_frequency(self):
        a = {'position': '8.0W', 'frequency': 11013, 'sources': ['x']}
        b = {'position': '8.0W', 'frequency': 11054, 'sources': ['x', 'y']}
        self.assertIs(sorted([a, b], key=P.order_key)[0], b)
        c = {'position': '8.0W', 'frequency': 11054, 'sources': ['x']}
        self.assertIs(sorted([a, c], key=P.order_key)[0], a)


class ServedRegistry(unittest.TestCase):
    def setUp(self):
        with open(FREQ, encoding='utf-8') as f:
            self.doc = json.load(f)

    def test_every_line_carries_the_number_a_viewer_types(self):
        bad = []
        for c in self.doc['channels']:
            for s in c.get('satellites') or []:
                want = P.tune_value(s)
                if s.get('frequency_tune_mhz') != want:
                    bad.append((c.get('channel_id'), s.get('frequency'), s.get('frequency_tune'),
                                s.get('frequency_tune_mhz'), want))
        self.assertEqual(bad, [])

    def test_a_stated_value_never_poses_as_a_measurement(self):
        bad = []
        for c in self.doc['channels']:
            for s in c.get('satellites') or []:
                kind = s.get('frequency_tune_kind')
                if kind not in ('stated', 'measured'):
                    bad.append((c.get('channel_id'), s.get('satellite'), kind))
                elif kind == 'stated' and s.get('frequency_tune') is None:
                    bad.append((c.get('channel_id'), s.get('satellite'), 'stated with no stated value'))
                elif kind == 'measured' and s.get('frequency_tune_mhz') != s.get('frequency'):
                    bad.append((c.get('channel_id'), s.get('satellite'), 'measured but the number is not the centre'))
        self.assertEqual(bad, [])

    def test_the_registry_tune_agrees_with_the_published_layer(self):
        """The card prints the layer's number; the app reads the registry's. One fact, one value."""
        layer = json.load(open(os.path.join(ROOT, 'match_satellite_verified.json'), encoding='utf-8'))
        served = {}
        for r in layer.get('matches') or layer.get('rows') or []:
            for b in r.get('broadcasts') or []:
                if b.get('frequency_tune_mhz') is None:
                    continue
                served[(b.get('channel_id'), b.get('satellite'), b.get('position'),
                        b.get('frequency_centre_mhz'))] = b['frequency_tune_mhz']
        ours = {}
        for c in self.doc['channels']:
            for s in c.get('satellites') or []:
                if s.get('frequency_tune_mhz') is None:
                    continue
                ours[(c.get('channel_id'), s.get('satellite'), s.get('position'),
                      s.get('frequency'))] = s['frequency_tune_mhz']
        shared = set(served) & set(ours)
        self.assertGreater(len(shared), 60, 'the two files stopped describing the same lines')
        disagree = [(k, served[k], ours[k]) for k in shared if served[k] != ours[k]]
        self.assertEqual(disagree, [])

    def test_every_channel_with_a_line_carries_exactly_one_primary(self):
        bad = []
        for c in self.doc['channels']:
            live = P.publishable(c)
            if not live:
                continue
            n = sum(1 for s in live if s.get('primary_line') is True)
            if n != 1:
                bad.append((c.get('channel_id'), n))
        self.assertEqual(bad, [])

    def test_the_primary_is_the_one_the_rule_names(self):
        bad = []
        for c in self.doc['channels']:
            live = P.publishable(c)
            if not live:
                continue
            want = sorted(live, key=P.order_key)[0]
            got = [s for s in live if s.get('primary_line') is True]
            if len(got) != 1 or got[0] is not want:
                bad.append((c.get('channel_id'), want.get('frequency'), [g.get('frequency') for g in got]))
        self.assertEqual(bad, [])

    def test_a_run_changes_no_stored_value(self):
        before = P.values(json.loads(json.dumps(self.doc)))
        copy = json.loads(json.dumps(self.doc))
        for c in copy['channels']:
            P.tune(c)
        self.assertEqual(P.values(copy), before)


if __name__ == '__main__':
    unittest.main()
