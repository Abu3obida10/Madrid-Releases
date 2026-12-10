"""One platform, one label, and «شاهد» is not MBC.

Owner 2026-12-10 (parent): «stc tv → STC» and «شاشا → Shasha» are the same platform spelled twice, so the card
prints one name for each; «شاهد» stays شاهد, because it is the online route while MBC is the satellite route and
merging them sends him looking for a satellite he does not have. And the spellings he named himself - «star player»
and «stars player hd» - are Starz Play.

The test ships with the patch that makes these true: a test that asserts a value the code does not produce is a red
suite on main, which is how the «star player» assertion landed before this file existed.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if os.path.join(ROOT, 'scripts') not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import channel_merge as cm                                                # noqa: E402
import build_broadcasts as bb                                            # noqa: E402

ALIASES = {'MBC': ['mbc'], 'Shasha': ['shasha'], 'STC': ['stc']}
EXACT = {'Thmanyah': ['ثمانية']}


def doc():
    return {'platform_aliases': dict(ALIASES), 'platform_aliases_exact': dict(EXACT), 'matches': []}


def rows(*names):
    return [{'match_key': '2026-12-11|19:30|ys:1|ys:2',
             'broadcasts': [{'channel': name, 'channel_kind': 'tv'}]} for name in names]


def filled(*names):
    rs = rows(*names)
    cm.platform_alias_fill(doc(), rs)
    return [r['broadcasts'][0].get('platform') for r in rs]


class TheSpellingsHeNamedResolve(unittest.TestCase):
    def test_star_player_is_starz_play(self):
        self.assertEqual(['Starz Play'], filled('star player'))

    def test_stars_player_hd_is_starz_play(self):
        self.assertEqual(['Starz Play'], filled('stars player hd'))

    def test_stc_tv_is_stc(self):
        self.assertEqual(['STC'], filled('stc tv'))

    def test_shasha_is_shasha(self):
        self.assertEqual(['Shasha'], filled('شاشا'))


class ShahidIsItsOwnPlatform(unittest.TestCase):
    def test_a_shahid_channel_is_named_shahid(self):
        self.assertEqual(['شاهد'], filled('شاهد'))

    def test_shahid_never_resolves_to_mbc(self):
        # the row says where he watches; MBC is the satellite route and a different platform
        self.assertNotIn('MBC', filled('شاهد', 'shahid'))

    def test_a_numbered_sibling_is_named_through_the_table_whole_name(self):
        # «ثمانية 1» is a channel of the Thmanyah network, and the token cannot claim it - the whole name with the
        # number dropped can. Empty on the card was the side effect, not the rule.
        got, how = cm.platform_from_table('ثمانية 1', bb.build_platform_index({'Thmanyah': ['ثمانية']}, EXACT), EXACT)
        self.assertEqual(('Thmanyah', 'suffix'), (got, how))

    def test_the_table_can_spell_it(self):
        # a table that cannot name شاهد leaves the next person to fold it into its network by hand
        self.assertIn('شاهد', cm.PLATFORM_ALIASES_ADDED)


class ALabelASourceWroteItsOwnWayIsPrintedAsThePlatform(unittest.TestCase):
    def test_stc_tv_becomes_stc(self):
        self.assertEqual('STC', cm.canon_platform('stc tv'))

    def test_shasha_in_arabic_becomes_shasha(self):
        self.assertEqual('Shasha', cm.canon_platform('شاشا'))

    def test_shahid_is_left_exactly_as_it_is(self):
        self.assertEqual('شاهد', cm.canon_platform('شاهد'))

    def test_a_platform_with_one_spelling_is_untouched(self):
        self.assertEqual('MBC', cm.canon_platform('MBC'))
        self.assertIsNone(cm.canon_platform(None))

    def test_every_rewrite_is_counted(self):
        before = cm.platform_label_unified()
        cm.canon_platform('stc tv')
        self.assertEqual(before + 1, cm.platform_label_unified())
        cm.canon_platform('STC')
        self.assertEqual(before + 1, cm.platform_label_unified())
