"""The served channel registry: every row says what it is, and only a platform prints a service name.

Owner 2026-12-07: the card reads name, kind and platform from here. A row with no kind renders as neither
satellite nor platform, and a platform row with no service name is a name with nothing behind it.
"""
import json
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOC = json.load(open(os.path.join(ROOT, 'channels_frequencies.json'), encoding='utf-8'))
CHANNELS = DOC['channels']
KINDS = {'tv', 'app', 'terrestrial'}


class Registry(unittest.TestCase):
    def test_every_channel_says_what_it_is(self):
        self.assertEqual([c['channel_ar'] for c in CHANNELS if c.get('kind') not in KINDS], [])

    def test_only_a_platform_carries_a_service_name(self):
        self.assertEqual([c['channel_ar'] for c in CHANNELS
                          if bool(c.get('platform')) != (c.get('kind') == 'app')], [])

    def test_an_app_carries_no_frequency(self):
        self.assertEqual([c['channel_ar'] for c in CHANNELS
                          if c.get('kind') == 'app' and c.get('satellites')], [])

    def test_a_terrestrial_channel_carries_no_frequency(self):
        self.assertEqual([c['channel_ar'] for c in CHANNELS
                          if c.get('kind') == 'terrestrial' and c.get('satellites')], [])

    def test_every_channel_id_is_unique(self):
        ids = [c['channel_id'] for c in CHANNELS]
        self.assertEqual(len(ids), len(set(ids)))

    def test_one_orbital_position_one_spelling(self):
        bad = [(c['channel_ar'], s['position']) for c in CHANNELS for s in c.get('satellites') or []
               if s.get('position') not in ('26.0E', '7.0W', '8.0W', '42.0E')]
        self.assertEqual(bad, [])

    def test_the_counts_block_describes_the_file(self):
        c = DOC['counts']
        self.assertEqual(c['channels'], len(CHANNELS))
        self.assertEqual(c['with_frequency'], sum(1 for x in CHANNELS if x.get('satellites')))
        self.assertEqual(c['app_only'], sum(1 for x in CHANNELS if x.get('app_only')))
        self.assertEqual(c['terrestrial'], sum(1 for x in CHANNELS if x.get('kind') == 'terrestrial'))


if __name__ == '__main__':
    unittest.main()
