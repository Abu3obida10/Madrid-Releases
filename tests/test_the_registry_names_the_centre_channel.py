"""The registry decides a channel's name; a token inside the name does not.

2026-12-17 (parent 00:42 EET): "قاعدة السجل تغلب توكن الاسم". The centre carried one channel under three spellings -
`إم بي سي شاهد رياضة` on 50 fixtures, `MBC شاهد | رياضة` on 5 and `شاهد` on 1 - because the projection copies
whichever spelling the channel row happens to carry. The registry holds one row for that channel: `channel_id:
shahid`, display name `إم بي سي شاهد رياضة`, the other two spellings as aliases. The record wins, and a label the
registry does not hold is copied unchanged.
"""
import importlib.util
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

SHAHID = {'channel_id': 'shahid', 'channel_ar': 'إم بي سي شاهد رياضة',
          'aliases_ar': ['MBC شاهد رياضة', 'MBC شاهد', 'MBC SHAHID', 'شاهد رياضة', 'شاهد'],
          'platform': 'شاهد'}
TOMBSTONE = {'channel_id': 'old-shahid', 'channel_ar': 'شاهد قديم', 'merged_into': 'shahid'}
REGISTRY = [SHAHID, TOMBSTONE]


def load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, 'scripts', name + '.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod._registry_rows = lambda: REGISTRY
    return mod


PROJ = load('project_center_from_channels')


class TheRegistryNamesTheChannel(unittest.TestCase):
    def test_every_alias_of_the_channel_is_written_as_the_one_display_name(self):
        for label in ('إم بي سي شاهد رياضة', 'MBC شاهد | رياضة', 'MBC شاهد', 'شاهد'):
            self.assertEqual(PROJ.display_name(label), 'إم بي سي شاهد رياضة', label)

    def test_a_label_the_registry_does_not_hold_is_copied_unchanged(self):
        self.assertEqual(PROJ.display_name('قناة مش في السجل'), 'قناة مش في السجل')
        self.assertEqual(PROJ.display_name(''), '', 'an empty name stays empty; it is never filled')
        self.assertIsNone(PROJ.display_name(None))

    def test_a_merged_row_publishes_no_name(self):
        self.assertEqual(PROJ.display_name('شاهد قديم'), 'شاهد قديم', 'the tombstone is not a display name for anything')


if __name__ == '__main__':
    unittest.main(verbosity=2)
