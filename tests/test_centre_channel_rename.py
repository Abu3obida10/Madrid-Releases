"""A row prints the channel's registry name, not one source's spelling of it.

Owner 2026-12-07 (parent): the registry rename only reached a Latin label on an Arabic bar. Two rows printed
«دبي الرياضية» where the registry's channel is «دبي الرياضية 1», both spellings being the one channel, so the
card printed a name the app's own registry does not use. These tests pin the narrow rule that fixes it: the
row's own name is resolved through the registry, so the change is a spelling the registry declares, never a
guess at which channel the row means.
"""
import importlib.util
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

_spec = importlib.util.spec_from_file_location('build_match_center', os.path.join(ROOT, 'scripts',
                                                                                 'build_match_center.py'))
bmc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bmc)


class TheRegistryNamesTheChannel(unittest.TestCase):
    def test_an_arabic_alias_is_renamed_to_the_registry_name(self):
        rec = {'match_key': 'k', 'channel_ar': 'دبي الرياضية'}
        bmc.apply_channels(rec, {'channel': 'دبي الرياضية'})
        self.assertEqual(rec['channel_ar'], 'دبي الرياضية 1')
        self.assertEqual(rec['channel_ar_previous'], 'دبي الرياضية')

    def test_a_name_the_registry_does_not_know_is_left_alone(self):
        rec = {'match_key': 'k', 'channel_ar': 'قناة ليست في السجل'}
        bmc.apply_channels(rec, {'channel': 'قناة ليست في السجل'})
        self.assertEqual(rec['channel_ar'], 'قناة ليست في السجل')
        self.assertNotIn('channel_ar_previous', rec)

    def test_a_latin_label_takes_the_registry_arabic_name(self):
        rec = {'match_key': 'k', 'channel_ar': 'beIN SPORTS 1'}
        bmc.apply_channels(rec, {'channel': 'beIN SPORTS 1'})
        self.assertTrue(bmc.ARABIC_RE.search(rec['channel_ar'] or ''), 'a Latin label stayed on the card')
        self.assertEqual(rec['channel_ar_previous'], 'beIN SPORTS 1')

    def test_a_name_a_correction_set_is_not_overruled_by_the_registry(self):
        rec = {'match_key': 'k', 'channel_ar': 'دبي الرياضية', 'channel_ar_renamed_from': 'دبي'}
        bmc.apply_channels(rec, {'channel': 'دبي الرياضية'})
        self.assertEqual(rec['channel_ar'], 'دبي الرياضية', 'a written correction was overruled by a spelling')

    def test_a_rename_does_not_loop(self):
        rec = {'match_key': 'k', 'channel_ar': 'دبي الرياضية'}
        bmc.apply_channels(rec, {'channel': 'دبي الرياضية'})
        once = dict(rec)
        bmc.apply_channels(rec, {'channel': 'دبي الرياضية'})
        self.assertEqual(rec['channel_ar'], once['channel_ar'], 'the second pass renamed it again')
        self.assertEqual(rec.get('channel_ar_previous'), once.get('channel_ar_previous'))


if __name__ == '__main__':
    unittest.main()
