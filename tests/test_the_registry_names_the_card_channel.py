"""The name the card prints comes from the registry, not from whichever listing named the channel.

Parent 2026-12-17 06:45 EET: the first patch went into `project_center_from_channels.py`, which never writes
`channels[].name` - the array the card prints - so it changed nothing on a 1285-row run. The writer is
`build_match_center.channels_for.add`, which took the listing's spelling straight through `channel_brand`.
Measured on the published centre (1769 channel entries): one channel reached it as
`إم بي سي شاهد رياضة` (50), `MBC شاهد | رياضة` (5), `MBC Shahid منصة شاهد` (1) and `شاهد` (1).

The registry already publishes one name per channel and `registry_channel_name` already answers it - it was wired
into `channel_ar` and never into this entry. Its fold also kept a trailing «| رياضة», so the pipe spelling missed
the alias it should have matched; both folds are indexed now.
"""
import importlib.util
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))


def load():
    sys.argv = ['x']
    spec = importlib.util.spec_from_file_location('bmc_names', os.path.join(ROOT, 'scripts', 'build_match_center.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


B = load()
SHAHID = 'إم بي سي شاهد رياضة'


class TheOneName(unittest.TestCase):
    def test_every_spelling_of_the_channel_resolves_to_the_registry_name(self):
        for spelling in ('إم بي سي شاهد رياضة', 'MBC شاهد | رياضة', 'MBC شاهد', 'شاهد', 'MBC Shahid منصة شاهد'):
            self.assertEqual(B.registry_channel_name(spelling), SHAHID, spelling)

    def test_a_name_the_registry_does_not_hold_is_returned_unchanged(self):
        self.assertEqual(B.registry_channel_name('قناة مش في السجل'), 'قناة مش في السجل')
        self.assertEqual(B.registry_channel_name(''), '')
        self.assertEqual(B.registry_channel_name(None), None)

    def test_a_picture_quality_suffix_is_the_same_channel(self):
        """`بي إن سبورت HD` is `بي إن سبورت`: one label, two entries, measured on the published file.

        The suffix is stripped only when the full label is not itself in the registry, so a channel whose own name
        ends that way keeps it - `One HD` is a registry name and resolves to itself.
        """
        self.assertEqual(B.registry_channel_name('بي إن سبورت HD'), 'بي إن سبورت')
        self.assertEqual(B.registry_channel_name('One HD'), 'One HD')

    def test_a_latin_spelling_prints_the_registry_name(self):
        """The same rule `channel_ar` has had since 2026-12-07: the registry's name is the printed one."""
        self.assertEqual(B.registry_channel_name('beIN SPORTS 1'), 'بي إن سبورت 1')


class TheFinalPass(unittest.TestCase):
    def test_the_pass_renames_a_carried_entry_and_keeps_the_old_spelling(self):
        rec = {'channels': [{'name': 'MBC شاهد | رياضة', 'channel_id': 'shahid'},
                            {'name': 'قناة مش في السجل'}]}
        self.assertEqual(B.name_the_channels_from_the_registry(rec), 1)
        self.assertEqual(rec['channels'][0]['name'], SHAHID)
        self.assertEqual(rec['channels'][0]['name_previous'], 'MBC شاهد | رياضة')
        self.assertEqual(rec['channels'][1]['name'], 'قناة مش في السجل')


class TheCardEntry(unittest.TestCase):
    def entry_name(self, listed):
        rec = {'date': '2026-12-20', 'home_ar': 'اوروبا', 'away_ar': 'رايو', 'channel_primary': listed}
        entries = B.channels_for(rec, {}, {})
        self.assertTrue(entries, 'the row carries a channel, so it gets an entry')
        return entries[0]['name']

    def test_the_entry_the_card_prints_carries_the_registry_name(self):
        self.assertEqual(self.entry_name('MBC شاهد | رياضة'), SHAHID)
        self.assertEqual(self.entry_name('شاهد'), SHAHID)

    def test_a_label_the_registry_has_not_settled_keeps_its_spelling(self):
        """`Premier Sports 1` is an alias of `Premier Sports 1 UK` AND `premiersport1` is its own row.

        «UK» names a different feed, not another spelling, so the rename waits for the channel owner (parent
        2026-12-17 06:47 EET). The pass leaves it as published and does not silently pick one of the two rows.
        """
        rec = {'date': '2026-12-20', 'home_ar': 'اوروبا', 'away_ar': 'رايو',
               'channels': [{'name': 'Premier Sports 1', 'channel_id': 'premiersports1uk'}]}
        self.assertEqual(B.name_the_channels_from_the_registry(rec), 0)
        self.assertEqual(rec['channels'][0]['name'], 'Premier Sports 1')

    def test_an_unknown_name_is_still_printed_as_written(self):
        self.assertEqual(self.entry_name('قناة مش في السجل'), 'قناة مش في السجل')


if __name__ == '__main__':
    unittest.main(verbosity=2)
