"""A platform whose numbered channels are channels of their own is matched by its whole name, never by a token.

Owner 2026-12-09 (parent 00:41 EET): «ثمانية» is a whole word inside «ثمانية 2», so a token test cannot tell the
platform from its sibling channel, and the field ended up written by two lanes with different answers. A platform
listed under platform_aliases_exact contributes no token: it is matched against the whole name only.

The rest of the table is untouched - beIN, stc, Dubai Sports and MBC keep the token matching they have today, and
the two rows named below are the only ones on the served wire that change.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_broadcasts as B  # noqa: E402


def feed():
    with open(os.path.join(ROOT, 'match_channels.json'), encoding='utf-8') as fh:
        return json.load(fh)


class ThmanyahIsMatchedByWholeName(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = feed()
        cls.exact = cls.doc.get('platform_aliases_exact') or {}
        cls.idx = B.build_platform_index(cls.doc.get('platform_aliases'), cls.exact)

    def test_the_platform_itself_still_resolves(self):
        self.assertEqual(B.platform_of('ثمانية', self.idx, self.exact), 'Thmanyah')

    def test_the_app_still_resolves(self):
        self.assertEqual(B.platform_of('تطبيق ثمانية', self.idx, self.exact), 'Thmanyah')

    def test_the_numbered_siblings_are_channels_and_carry_no_platform(self):
        for name in ('ثمانية 1', 'ثمانية 2', 'ثمانية 3'):
            self.assertIsNone(B.platform_of(name, self.idx, self.exact), name)

    def test_the_platforms_channels_label_keeps_the_platform(self):
        """«قنوات ثمانية» names the network's channels, not one channel, so it stays on the platform."""
        self.assertEqual(B.platform_of('قنوات ثمانية', self.idx, self.exact), 'Thmanyah')


class TheRestOfTheTableIsUntouched(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = feed()
        cls.exact = cls.doc.get('platform_aliases_exact') or {}
        cls.new = B.build_platform_index(cls.doc.get('platform_aliases'), cls.exact)
        cls.old = B.build_platform_index(cls.doc.get('platform_aliases'))

    def test_the_other_platforms_answer_exactly_as_before(self):
        for name in ('بي إن سبورت 1', 'beIN SPORTS XTRA 3', 'stc tv / StarzPlay', 'دبي الرياضية 2',
                     'MBC شاهد | رياضة', 'منصة شاشا', 'الشارقة الرياضية 2'):
            self.assertEqual(B.platform_of(name, self.new, self.exact), B.platform_of(name, self.old), name)

    def test_only_thmanyah_is_listed_as_exact(self):
        self.assertEqual(sorted(self.exact), ['Thmanyah'])


if __name__ == '__main__':
    unittest.main()
