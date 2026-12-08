"""A channel name is not a platform: «ثمانية 2» is the registry channel thmanyah2, not a platform label.

Owner 2026-12-09 (parent 00:38 EET): five broadcasts on the served file carried platform «ثمانية 2» - a channel name
in the platform field - because channel_alias_ar.json listed that label as a platform of thmanyah-app instead of as
the channel the registry already has. The same class as the id defect: a name where an identifier belongs.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import channel_merge as M  # noqa: E402
import build_broadcasts as B  # noqa: E402
import build_match_sat_verified as V  # noqa: E402


def aliases():
    with open(os.path.join(ROOT, 'channel_alias_ar.json'), encoding='utf-8') as fh:
        return json.load(fh)['aliases']


def registry_ids():
    with open(os.path.join(ROOT, 'channels_frequencies.json'), encoding='utf-8') as fh:
        return {c['channel_id'] for c in json.load(fh).get('channels') or [] if c.get('channel_id')}


class Thmanyah2IsAChannel(unittest.TestCase):
    def test_the_label_is_the_registry_channel(self):
        entry = next(a for a in aliases() if a.get('app_name') == 'ثمانية 2')
        self.assertEqual(entry.get('channel_id'), 'thmanyah2')
        self.assertEqual(entry.get('channel_kind'), 'tv')
        self.assertEqual(entry.get('status'), 'mapped')
        self.assertIn('thmanyah2', registry_ids())

    def test_the_label_is_no_longer_offered_as_a_platform(self):
        """The question is not which key it hides under: the label must not be a platform for any channel."""
        self.assertNotIn('ثمانية 2', [n for names in M.platform_names().values() for n in names])
        self.assertIsNone(M.pick_platform('thmanyah2', 'ثمانية 2', M.platform_names()))

    def test_two_ids_that_differ_only_by_punctuation_are_not_one_key(self):
        """norm() folds punctuation away, so thmanyah-app and thmanyahapp used to share one key: the tv channel
        and the app channel of one network answered for each other."""
        plats = {'thmanyah-app': ['ثمانية 2'], 'thmanyahapp': ['ثمانية']}
        self.assertEqual(M.pick_platform('thmanyah-app', 'ثمانية 2', plats), 'ثمانية 2')
        self.assertEqual(M.pick_platform('thmanyahapp', 'ثمانية', plats), 'ثمانية')
        self.assertIsNone(M.pick_platform('thmanyah2', 'ثمانية 2', plats))

    def test_the_channel_id_builder_resolves_the_label(self):
        self.assertEqual(B.channel_ids().get(B.norm('ثمانية 2')), 'thmanyah2')


class TheAliasTableKeepsIdsAndPlatformsApart(unittest.TestCase):
    """The rule the table broke, applied to every row: a mapped label names a registry channel, and a platform
    label names no channel at all."""

    def test_every_mapped_channel_id_is_a_registry_key(self):
        ids = registry_ids()
        bad = [(a.get('app_name'), a.get('channel_id')) for a in aliases()
               if a.get('status') == 'mapped' and a.get('channel_id') and a['channel_id'] not in ids]
        self.assertEqual(bad, [], 'a mapped label names a channel the registry does not carry: %r' % (bad[:20],))

    def test_a_platform_label_names_no_channel(self):
        bad = [a.get('app_name') for a in aliases()
               if a.get('status') == 'platform' and a.get('channel_id')]
        self.assertEqual(bad, [], 'a platform label carries a channel id: %r' % (bad[:20],))


    def test_every_platform_id_is_a_registry_key(self):
        """The fourth test guards channel_id and let the platform_id through: a dead platform id is the same
        defect one field over, and the served file carried two of them."""
        ids = registry_ids()
        bad = [(a.get('app_name'), a.get('platform_id')) for a in aliases()
               if a.get('platform_id') and a['platform_id'] not in ids]
        self.assertEqual(bad, [], 'a platform label names a channel the registry does not carry: %r' % (bad[:20],))


class TheWriterNamesOnlyLiveIds(unittest.TestCase):
    """The table above is rebuilt from this writer, so the ids are checked where they are written, not only in
    the file the last build left behind."""

    def test_every_platform_in_the_writer_is_a_registry_key(self):
        ids = registry_ids()
        bad = {lab: cid for lab, cid in V.PLATFORMS.items() if cid not in ids}
        self.assertEqual(bad, {}, 'the writer would put a dead platform id on the row: %r' % (bad,))

    def test_the_app_label_is_not_a_name_rule(self):
        """A name rule returns a channel id and the row is written as mapped/tv, so an app label resolved by a
        rule would claim a transponder it does not have."""
        ids = {c['channel_id']: c for c in json.load(open(os.path.join(ROOT, 'channels_frequencies.json'),
                                                          encoding='utf-8')).get('channels') or []}
        self.assertIsNone(V.resolve('تطبيق ثمانية', ids)[0])
        self.assertEqual(V.PLATFORMS.get('تطبيق ثمانية'), 'thmanyahapp')


if __name__ == '__main__':
    unittest.main()
