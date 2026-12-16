"""An app is not a channel: it gets its own field, and a TV channel still wins the slot.

Owner 2026-12-16 19:49 Cairo (parent): «ثمانية» stood in the channel slot on seven rows and the owner complained
about a platform name in a channel field. The app moves to `channel_app`, written only when the row names no TV
channel at all - so a row that has both keeps its TV channel and the app adds nothing.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_match_center as B  # noqa: E402

APP = {'name': 'تطبيق ثمانية', 'kind': 'app'}
TV = {'name': 'ثمانية 3', 'kind': 'tv'}


def row(chans, channel_ar=None, **extra):
    rec = {'match_key': 'k', 'channels': chans, 'channel_ar': channel_ar}
    rec.update(extra)
    return rec


class AnAppIsNotAChannel(unittest.TestCase):
    def test_an_app_only_row_gets_channel_app(self):
        rec = row([APP])
        B.derive_channel_app([rec])
        self.assertEqual('تطبيق ثمانية', rec.get('channel_app'))
        self.assertIsNone(rec.get('channel_ar'), 'the app must not be written into the channel slot')

    def test_a_row_with_a_tv_channel_gets_no_channel_app(self):
        rec = row([APP, TV])
        B.derive_channel_app([rec])
        self.assertNotIn('channel_app', rec)

    def test_a_row_that_already_has_a_channel_gets_no_channel_app(self):
        rec = row([APP], channel_ar='ثمانية 3')
        B.derive_channel_app([rec])
        self.assertNotIn('channel_app', rec)

    def test_a_stale_channel_app_is_removed_when_a_tv_channel_arrives(self):
        rec = row([APP, TV], channel_app='تطبيق ثمانية')
        B.derive_channel_app([rec])
        self.assertNotIn('channel_app', rec)

    def test_the_slot_gets_the_tv_channel_the_row_already_names(self):
        rec = row([APP, TV])
        B.fill_channel_ar_from_a_named_tv_channel([rec])
        self.assertEqual('ثمانية 3', rec.get('channel_ar'))

    def test_a_source_value_in_the_slot_is_never_overwritten(self):
        rec = row([TV], channel_ar='beIN SPORTS 1')
        B.fill_channel_ar_from_a_named_tv_channel([rec])
        self.assertEqual('beIN SPORTS 1', rec.get('channel_ar'))

    def test_an_app_alone_does_not_fill_the_channel_slot(self):
        rec = row([APP])
        B.fill_channel_ar_from_a_named_tv_channel([rec])
        self.assertIsNone(rec.get('channel_ar'), 'a platform is not a channel')

    def test_a_row_with_no_kind_at_all_gets_nothing(self):
        rec = row([{'name': 'x', 'kind': None}])
        B.derive_channel_app([rec])
        self.assertNotIn('channel_app', rec)


if __name__ == '__main__':
    unittest.main()
