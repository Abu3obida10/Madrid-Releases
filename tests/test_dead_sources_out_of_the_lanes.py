"""The dead sources are out of both lanes, and the record of why stays where the fetch list can see it.

Owner 2026-12-10 (parent 15:00): of the sources that produce nothing, seven have no hope of producing
anything - two do not exist, one is a restream channel that is out by decision, one is a screen name and not
a platform, one has been silent for twelve days, one answers 403 to everything but a browser, and one
publishes a competition list that links away instead of a table of fixtures. Six were already recorded; OWSR_3
was still fetched every cycle for channel rows it cannot produce.

The rule: a dead source is not in the fetch list of either lane, and its measurement is still readable. A name
that leaves the list without its record reads as "nobody looked", which is the opposite of what was measured.
"""
import datetime
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import channel_merge as CM  # noqa: E402
import telegram_channels_status as TCS  # noqa: E402
import build_news_ticker as BNT  # noqa: E402

# The seven that cannot produce a row, with where the record lives.
# The seven the parent closed on 2026-12-10 15:00: two that do not exist, one restream channel out by
# decision, one screen name that is not a platform, one silent for twelve days, one that answers 403 to
# everything but a browser, and one that publishes a competition list linking away instead of a table.
DEAD = {
    'OWSR_3': 'no_table: a competition list that links to live-feed.net, no fixture and no channel',
    'matches_today2317260': 'the username is gone: t.me answers the contact page',
    'connecttechnologyplus': 'restream m3u8 links, out by decision',
    'AlwanSports': 'silent for twelve days at the measurement',
}
# Not channels in either lane, and never were: nothing to remove, so the test says so instead of pretending.
NOT_A_CHANNEL = {
    'fixturesonsat': 'the name is in no file in the repo, once',
    'liveonsat.com': '403 to every non-browser request, and the page is not to be read',
    'الوان': 'a name on the screen, not a platform',
}


class DeadSourcesAreOut(unittest.TestCase):
    def test_none_of_them_is_fetched_for_channel_rows(self):
        for name in list(DEAD) + list(NOT_A_CHANNEL):
            self.assertNotIn(name, CM.TG, name)

    def test_none_of_them_is_fetched_for_news(self):
        # a name closed in the shared registry leaves both lanes; a quiet channel is paused by the clock at
        # fetch time (CHANNEL_PAUSE_HOURS), so for that one the test is the measurement, not the list
        for name in ('OWSR_3', 'matches_today2317260', 'connecttechnologyplus'):
            self.assertNotIn(name, BNT.CHANNELS, name)
        rec = CM.TG_PAUSED['AlwanSports']
        quiet_hours = (datetime.datetime(2026, 12, 10, 15, 0)
                       - datetime.datetime.strptime(rec['last_post_at'][:19], '%Y-%m-%dT%H:%M:%S')
                       ).total_seconds() / 3600.0
        self.assertGreater(quiet_hours, BNT.CHANNEL_PAUSE_HOURS,
                           'AlwanSports would be fetched again at %s' % rec['last_post_at'])

    def test_the_names_that_are_not_channels_are_in_neither_list(self):
        for name in NOT_A_CHANNEL:
            self.assertNotIn(name, BNT.CHANNELS, name)

    def test_each_one_keeps_the_measurement_that_took_it_out(self):
        for name in DEAD:
            rec = CM.TG_PAUSED.get(name) or TCS.NOT_FETCHED.get(name)
            self.assertTrue(rec, '%s left the list with no record' % name)
            self.assertTrue(rec.get('why'), name)
            self.assertTrue(rec.get('measured_at'), name)

    def test_owsr_3_says_what_it_carries_instead(self):
        rec = TCS.NOT_FETCHED['OWSR_3']
        self.assertEqual(rec['state'], 'no_table')
        self.assertIn('live-feed.net', rec['why'])
        self.assertEqual(rec['last_post_at'], '2026-12-10T06:53:08Z')

    def test_the_channels_that_do_produce_are_still_fetched(self):
        # the counter to the removal: these three carried news and ticks in the 11:35Z run
        for name in ('magicoo3', 'sport_news_6', 'Offsideahdaff'):
            self.assertIn(name, CM.TG, name)


if __name__ == '__main__':
    unittest.main()
