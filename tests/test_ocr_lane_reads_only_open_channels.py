"""The OCR lane reads the channels the registry still has open, and matches_today2 is closed by its number.

Owner 2026-12-10 (parent 15:08): T4 measured the same way T6 was - by `contributed`, not by how good the read
looks. Its 19 posts are subscription adverts with one picture each; the fixture table is inside the picture and
the caption only names the round. On the round-15 picture tesseract read 787 characters, mangled the team names
(«الدرعيخ» for الدرعية, «الشيحاء» for الشباب), and two lines did name a commentator the centre already knows -
and neither could be attached to a fixture. `contributed` 0. So the channel closes as `read_no_yield`, and its
reason says the number rather than the impression.

The second half of the rule: this lane kept its own channel list, so a channel the other two lanes had already
closed was still costing six picture reads and six OCR runs a cycle. One registry, three lanes.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import telegram_channels_status as T  # noqa: E402
import telegram_ocr as O  # noqa: E402
import channel_merge as CM  # noqa: E402
import build_news_ticker as BNT  # noqa: E402


class ClosedChannelsAreNotRead(unittest.TestCase):
    def test_the_ocr_lane_reads_what_the_registry_has_open(self):
        self.assertEqual(O.CHANNELS, [c for c in O.CHANNELS_ALL if c not in T.NOT_FETCHED])

    def test_a_closed_channel_is_not_read_by_any_of_the_three_lanes(self):
        for name in ('OWSR_3', 'matches_today2', 'connecttechnologyplus', 'onsidear2'):
            self.assertNotIn(name, O.CHANNELS, name)
            self.assertNotIn(name, CM.TG, name)
            self.assertNotIn(name, BNT.CHANNELS, name)

    def test_the_channel_that_still_produces_is_still_read(self):
        for name in ('magicoo3', 'sport_news_6', 'Offsideahdaff'):
            self.assertIn(name, O.CHANNELS, name)

    def test_matches_today2_says_its_number_not_its_impression(self):
        rec = T.NOT_FETCHED['matches_today2']
        self.assertEqual(rec['state'], 'read_no_yield')
        self.assertIn('787', rec['why'], 'the reason must carry the measurement that closed it')
        self.assertIn('contributed 0', rec['why'])


if __name__ == '__main__':
    unittest.main()


class Onsidear2ClosedOnItsNumber(unittest.TestCase):
    """Owner 2026-12-10 (parent 15:11): closed on the number, not on the impression.

    The gap is real - 522 of the centre's 797 rows carry no commentator, 460 of them on upcoming matches - and
    the source covers none of it: 18 of its 20 posts are goal clips and 2 are pictures, and not one names a
    channel or a commentator. The reason on the record has to carry that, so the next reader does not have to
    open the channel again to find out why it is closed.
    """

    def test_the_reason_carries_the_gap_and_the_zero(self):
        why = T.NOT_FETCHED['onsidear2']['why']
        for number in ('522', '460'):
            self.assertIn(number, why, 'the gap it was measured against is missing from the reason')
        self.assertIn('صفر', why)
        self.assertIn('ولا واحد بيذكر قناة أو معلق', why)

    def test_it_is_still_out_of_every_lane(self):
        self.assertNotIn('onsidear2', O.CHANNELS)
        self.assertNotIn('onsidear2', CM.TG)
        self.assertNotIn('onsidear2', BNT.CHANNELS)
