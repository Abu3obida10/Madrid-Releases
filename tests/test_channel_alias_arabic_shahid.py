"""The Arabic spelling of the Shahid carrier is a platform row, not an unresolved one.

2026-12-17 (parent 00:40 EET). The published centre serves `channel_id: shahid` under three names -
`إم بي سي شاهد رياضة` (50 fixtures), `MBC شاهد | رياضة` (5) and `شاهد` (1) - and `channel_alias_ar.json` marked the
Arabic one `unresolved` / 'no rule for this label' with `candidates: []`, while the Latin spellings mapped to the
platform. `clean()` drops a `| ...` tail, so `MBC شاهد | رياضة` already folded onto 'mbc شاهد'; the Arabic label had
no such fold. It has one now, and it names the platform the centre names on those rows (`platform: شاهد`).
"""
import importlib.util
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))


def load():
    spec = importlib.util.spec_from_file_location('bsv_alias', os.path.join(ROOT, 'scripts', 'build_match_sat_verified.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


V = load()

ARABIC = 'إم بي سي شاهد رياضة'


class TheArabicShahidSpellingMaps(unittest.TestCase):
    def test_the_arabic_label_resolves_to_the_shahid_platform(self):
        self.assertEqual(V.PLATFORMS.get(V.clean(ARABIC).lower()), 'shahid')

    def test_every_spelling_of_the_carrier_reaches_the_same_platform(self):
        for label in (ARABIC, 'MBC شاهد', 'MBC شاهد | رياضة', 'MBC Shahid منصة شاهد', 'شاهد'):
            with self.subTest(label=label):
                self.assertEqual(V.PLATFORMS.get(V.clean(label).lower()), 'shahid', label)

    def test_the_arabic_label_is_not_left_to_the_no_rule_branch(self):
        """`resolve` answers 'no rule' for it; the platform table is what must catch it before that."""
        self.assertEqual(V.resolve(ARABIC, {})[1], 'no rule for this label')

    def test_the_pipe_tail_does_not_change_the_answer(self):
        self.assertEqual(V.PLATFORMS.get(V.clean('MBC شاهد | رياضة').lower()),
                         V.PLATFORMS.get(V.clean('MBC شاهد').lower()))


if __name__ == '__main__':
    unittest.main(verbosity=2)
