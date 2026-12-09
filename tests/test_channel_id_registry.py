"""The gate the owner asked for: every channel_id in match_channels.json is a registry key or null, and no
channel name carries two ids that disagree.

Owner 2026-12-07: eighteen channel_ids in the served file were display strings, and a name that carries more than
one id is a row two lanes disagreed about. This fails the publish, naming the rows, rather than letting either
through. The rule fails on the disagreement, not on the count: two ids on one name are fine when both resolve to
the same channel.
"""
import json
import os
import re
import unittest
import sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import ar_text as ar  # noqa: E402  the one Arabic fold

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CHANNELS = os.path.join(ROOT, 'match_channels.json')
REGISTRY = os.path.join(ROOT, 'channels_frequencies.json')


def norm(name):
    return ar .fold (name ,form =None ,keep =r'[^0-9a-z\u0600-\u06ff]+')


class ChannelIdRegistry(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(CHANNELS, encoding='utf-8') as fh:
            cls.feed = json.load(fh)
        with open(REGISTRY, encoding='utf-8') as fh:
            cls.registry = json.load(fh)
        cls.ids = {c['channel_id'] for c in cls.registry.get('channels') or [] if c.get('channel_id')}
        cls.rows = []
        for m in cls.feed.get('matches') or []:
            for key in ('broadcasts', 'pairs'):
                for r in m.get(key) or []:
                    cls.rows.append((m.get('match_key'), key, r))

    def test_every_channel_id_is_a_registry_key_or_null(self):
        self.assertTrue(self.ids, 'the registry holds no channels: the check cannot run')
        bad = [(k, w, r.get('channel_id'), r.get('channel'))
               for k, w, r in self.rows
               if r.get('channel_id') is not None and r.get('channel_id') not in self.ids]
        self.assertEqual(bad, [], 'channel_id not in channels_frequencies.json (match, list, id, name): %r' % (bad[:20],))

    def test_no_channel_name_carries_ids_that_disagree(self):
        by_name = {}
        for k, w, r in self.rows:
            nm, cid = norm(r.get('channel')), r.get('channel_id')
            if nm and cid:
                by_name.setdefault(nm, {}).setdefault(cid, set()).add(r.get('channel') or '')
        bad = {nm: sorted(v) for nm, v in by_name.items() if len(v) > 1}
        self.assertEqual(bad, {}, 'one channel name, ids that do not agree: %r' % (dict(list(bad.items())[:20]),))

    def test_a_row_naming_a_registry_channel_carries_its_id(self):
        """A row whose name is an exact registry name, alias or key must not be left without an id."""
        by_name = {}
        for c in self.registry.get('channels') or []:
            for s in [c.get('channel_ar')] + list(c.get('aliases_ar') or []):
                if s:
                    by_name.setdefault(norm(s), c['channel_id'])
            if c.get('channel_id'):
                by_name.setdefault(norm(c['channel_id']), c['channel_id'])
        bad = [(k, r.get('channel'), r.get('channel_id'))
               for k, w, r in self.rows
               if r.get('channel') and by_name.get(norm(r['channel'])) and r.get('channel_id') != by_name[norm(r['channel'])]]
        self.assertEqual(bad, [], 'row names a registry channel but carries another id (match, name, id): %r' % (bad[:20],))


if __name__ == '__main__':
    unittest.main()
