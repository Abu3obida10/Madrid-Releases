"""A channel that is read every cycle and produces nothing leaves the fetch list, with its measurement written down.

Owner 2026-12-10 (parent): «قارئ بيقرا ومالقاش حاجة = بيخلي الشكل يبان شغال». The six were measured with one GET each
on t.me/s at 13:58Z - all answered 200 with 15-20 posts, so none is dead; what they publish is adverts, goal videos,
religious posts, player news, results, and (in one case) restream links. The last one is the owner's own words: an
m3u8 is not a channel.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import channel_merge as M            # noqa: E402
import telegram_channels_status as S  # noqa: E402

SIX = ['matches_today2', 'Europaking_md26', 'FASTERGOALEGYY', 'YSMSPRZ72', 'onsidear2',
       'connecttechnologyplus']


class TheSixAreRecorded(unittest.TestCase):
    def test_each_carries_its_reason_its_last_post_and_the_date_it_was_measured(self):
        for name in SIX:
            rec = S.NOT_FETCHED[name]
            self.assertEqual('read_no_yield', rec['state'], name)
            self.assertTrue(rec['why'], name)
            self.assertTrue(rec['last_post_at'], name)
            self.assertTrue(rec['measured_at'], name)

    def test_the_restream_channel_carries_the_owners_reason(self):
        self.assertEqual('بتنشر لينكات ريبستريم، مش أسماء قنوات',
                         S.NOT_FETCHED['connecttechnologyplus']['why'])


class TheSixAreNotFetched(unittest.TestCase):
    def test_none_of_them_is_in_the_channel_lanes_fetch_list(self):
        for name in SIX:
            self.assertNotIn(name, M.TG, name)

    def test_the_pause_is_printed_on_every_run(self):
        skipped = M.paused_health()
        for name in SIX:
            self.assertIn(name, skipped, name)
            self.assertTrue(skipped[name]['why'], name)

    def test_the_news_lane_reads_the_same_registry(self):
        import build_news_ticker as B
        for name in SIX:
            self.assertNotIn(name, B.CHANNELS, name)

    def test_a_channel_that_was_not_measured_is_still_fetched(self):
        self.assertFalse(S.is_not_fetched('magicoo3'))


if __name__ == '__main__':
    unittest.main()
