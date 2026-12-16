"""Two defects wear one empty channel slot, and the guard keeps them apart - in two halves.

Owner 2026-12-16 19:49 Cairo (parent): twelve rows carried `channel_state: announced` with an empty `channel_ar`.
They were not one defect. A TV channel named in `channels[]` that never reached the slot is a regression and is
refused before the publish; a row whose only way to watch is an app is a fact and is only reported.

Measured on the served centre 2026-12-16T17:20:00Z (872 rows): 12 such rows - 7 naming a TV channel, 5 app-only,
0 of no known kind.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import channel_slot_guard as G  # noqa: E402

APP = {'name': 'تطبيق ثمانية', 'kind': 'app'}
TV = {'name': 'ثمانية 2', 'kind': 'tv'}


def row(key='k', chans=(), channel_ar=None, state='announced', **extra):
    rec = {'match_key': key, 'home_ar': 'أ', 'away_ar': 'ب', 'channels': list(chans),
           'channel_ar': channel_ar, 'channel_state': state}
    rec.update(extra)
    return rec


class LostChannels(unittest.TestCase):
    def test_a_channel_that_was_there_and_is_gone_is_named(self):
        lost = G.lost_channels([row(channel_ar=None)], [row(channel_ar='ثمانية 2')])
        self.assertEqual(1, len(lost))
        self.assertEqual('ثمانية 2', lost[0]['was'])

    def test_a_channel_that_is_still_there_is_not_lost(self):
        self.assertEqual([], G.lost_channels([row(channel_ar='ثمانية 2')], [row(channel_ar='ثمانية 2')]))

    def test_a_row_that_was_app_only_before_and_lost_the_app_is_named(self):
        lost = G.lost_channels([row()], [row(channel_app='تطبيق ثمانية')])
        self.assertEqual(1, len(lost))

    def test_a_fixture_that_was_called_off_has_no_channel_to_lose(self):
        self.assertEqual([], G.lost_channels([row(channel_ar=None, state='postponed')],
                                             [row(channel_ar='ثمانية 2')]))

    def test_a_row_that_was_not_in_the_previous_centre_is_not_a_regression(self):
        self.assertEqual([], G.lost_channels([row(key='new')], [row(key='old', channel_ar='ثمانية 2')]))


class AnnouncedWithNoSlot(unittest.TestCase):
    def test_a_tv_channel_in_the_row_is_the_one_the_slot_never_got(self):
        tv_pending, app_only, unknown = G.judge([row(chans=[TV])])
        self.assertEqual(1, len(tv_pending))
        self.assertEqual([], app_only)
        self.assertEqual([], unknown)

    def test_an_app_only_row_is_counted_and_is_not_the_red_half(self):
        tv_pending, app_only, unknown = G.judge([row(chans=[APP])])
        self.assertEqual([], tv_pending)
        self.assertEqual(1, len(app_only))

    def test_a_row_with_no_kind_at_all_is_not_called_either(self):
        tv_pending, app_only, unknown = G.judge([row(chans=[{'name': 'x', 'kind': None}])])
        self.assertEqual(1, len(unknown))

    def test_a_row_that_has_its_channel_is_not_in_any_of_them(self):
        tv_pending, app_only, unknown = G.judge([row(chans=[TV], channel_ar='ثمانية 2')])
        self.assertEqual([], tv_pending + app_only + unknown)


if __name__ == '__main__':
    unittest.main()
