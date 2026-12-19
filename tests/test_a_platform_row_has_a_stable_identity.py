"""A platform row carries an identity like every other row, so the guard keeps its absolute rule.

Owner 2026-12-19 (parent 10:45 EET): run #613 was refused at the push by three rows carrying «تطبيق ستارزبلاي» with
`platform=Starz Play` and no identity. The answer is not an exemption for platform rows - the guard's worth is that
every row can be compared with the file the run replaces - it is to give the row an identity: `platform:<slug>`,
from the row's own `platform=` string, which is the registry's and does not move when a source changes how it spells
the Arabic name.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import channel_merge as C  # noqa: E402


class APlatformRowHasAStableIdentity(unittest.TestCase):
    def test_the_four_platforms_get_the_identity_the_owner_named(self):
        self.assertEqual(C.platform_identity('Starz Play'), 'platform:starzplay')
        self.assertEqual(C.platform_identity('STC TV'), 'platform:stc-tv')
        self.assertEqual(C.platform_identity('شاشا'), 'platform:shasha')
        self.assertEqual(C.platform_identity('MBC شاهد'), 'platform:shahid')

    def test_the_slug_comes_from_the_platform_string_not_the_arabic_name(self):
        """A name the registry does not carry takes its identity from `platform=`, so a rename cannot change it."""
        a = C.channel_identity('منصة جديدة', None, 'Starz Play')
        b = C.channel_identity('اسم تاني خالص', None, 'Starz Play')
        self.assertEqual(a, 'platform:starzplay')
        self.assertEqual(b, 'platform:starzplay')
        # this is the exact name run #613 refused: the registry does not carry it, so the platform gives the identity
        self.assertEqual(C.channel_identity('تطبيق ستارزبلاي', None, 'Starz Play'), 'platform:starzplay')

    def test_a_platform_row_with_no_token_is_still_refused(self):
        """The guard is not weakened: no platform string means no identity, and the entry stays unidentified."""
        rows = [{'match_key': '2026-12-19|14:00|ys:1|ys:2',
                 'broadcasts': [{'channel': 'منصة جديدة', 'channel_id': None, 'platform': None}]}]
        kept, unidentified = C.platform_entries(rows)
        self.assertEqual(kept, {})
        self.assertEqual(len(unidentified), 1)

    def test_a_platform_row_with_a_token_is_counted(self):
        rows = [{'match_key': '2026-12-19|14:00|ys:1|ys:2',
                 'broadcasts': [{'channel': 'تطبيق ستارزبلاي', 'channel_id': None, 'platform': 'Starz Play'}]}]
        kept, unidentified = C.platform_entries(rows)
        self.assertEqual(unidentified, [])
        self.assertEqual(kept, {('2026-12-19|14:00|ys:1|ys:2', 'platform:starzplay'): 'Starz Play'})

    def test_a_placeholder_platform_mints_no_identity(self):
        """`unknown` is what a source writes when it does not know the platform: it is not one, and it mints nothing.

        Run #490 published five rows carrying `channel_id: platform:unknown` / `platform:bein`, and
        tests.test_channel_id_registry went red on both - a channel id must be a registry key or null.
        """
        self.assertEqual(C.platform_identity('unknown'), '')
        self.assertEqual(C.platform_identity('none'), '')
        self.assertEqual(C.channel_identity('TV 3', None, 'unknown'), '')

    def test_a_satellite_channel_with_a_platform_tag_keeps_no_minted_id(self):
        """«بي إن سبورت HD» carries `platform=beIN` and is a satellite channel: the platform is a tag, not its id."""
        self.assertFalse(C.looks_like_a_platform_name('بي إن سبورت HD'))
        self.assertEqual(C.platform_identity('beIN'), 'platform:bein')

    def test_the_refusal_line_still_fires_for_an_unidentified_entry(self):
        line = C.platform_refusal(1, 0, 0, unidentified=[('k', 'منصة جديدة', '')])
        self.assertIn('carry a platform and no identity', line)
        self.assertIsNone(C.platform_refusal(1, 0, 1, unidentified=[]))
