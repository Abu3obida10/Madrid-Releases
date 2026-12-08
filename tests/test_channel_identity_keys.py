"""A row's identity is its channel id, compared as the string it is.

Owner 2026-12-09: norm() folds punctuation away, so norm('thmanyah-app') and norm('thmanyahapp') are one key -
the tv channel and the app channel of one network. Under that key one row's carried fields and one row's platform
answer for the other's, and the platform gate that decides whether a value disappeared cannot tell which row lost
it. Only the name fallback stays normalised, because two spellings of one channel are still one row.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import channel_merge as M  # noqa: E402

TV2 = {'channel_id': 'thmanyah-app', 'channel': 'ثمانية 2'}
APP = {'channel_id': 'thmanyahapp', 'channel': 'تطبيق ثمانية'}


class TheIdIsTheIdentity(unittest.TestCase):
    def test_two_ids_that_differ_only_by_punctuation_are_two_rows(self):
        self.assertNotEqual(M.row_key('m', TV2), M.row_key('m', APP))

    def test_the_id_beats_the_display_name(self):
        self.assertEqual(M.row_key('m', APP), M.row_key('m', dict(APP, channel='اسم تاني')))

    def test_two_spellings_without_an_id_are_one_row(self):
        self.assertEqual(M.row_key('m', {'channel': 'beIN SPORTS 1'}), M.row_key('m', {'channel': 'beIN  Sports 1'}))


class ThePlatformGateSeesTheRightRow(unittest.TestCase):
    def rows(self, platform_of_app, platform_of_tv2='شاهد'):
        return [{'match_key': 'm', 'broadcasts': [
            dict(TV2, platform=platform_of_tv2), dict(APP, platform=platform_of_app)]}]

    def test_a_row_that_never_had_a_platform_is_not_reported_as_losing_one(self):
        """With the ids collapsed the app row's recorded platform answered for the tv row, which had none."""
        prev = {M.row_key('m', APP): 'ثمانية'}
        self.assertEqual(M.platform_losses(prev, self.rows('ثمانية', platform_of_tv2=None)), ([], []))

    def test_the_loss_is_attributed_to_the_row_that_lost_it(self):
        prev = {M.row_key('m', TV2): 'شاهد', M.row_key('m', APP): 'ثمانية'}
        recorded, blocking = M.platform_losses(prev, self.rows(None))
        self.assertEqual([i['channel_id'] for i in recorded + blocking], ['thmanyahapp'])
        self.assertEqual([i['platform'] for i in recorded + blocking], ['ثمانية'])


if __name__ == '__main__':
    unittest.main()
