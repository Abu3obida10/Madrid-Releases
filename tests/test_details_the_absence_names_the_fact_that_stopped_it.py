#!/usr/bin/env python3
"""A finished match with no player numbers names the fact that actually stopped it.

Owner 2026-12-11 (parent): the sentence was right about the resolver and wrong about the cause. Measured on the 388
silent finished documents at a037590be: 354 carry a FotMob match id, and the 365 resolver excludes those by design
because FotMob was meant to carry them - FotMob is not a permitted source, so nothing fills them and the row blamed
a day the resolver never queued. The three sentences below are the three different facts, and each says its own.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_match_details_feed as feed  # noqa: E402

MK = '2026-12-05|17:00|ys:1|ys:2'


class EachFactGetsItsOwnSentence(unittest.TestCase):
    def test_a_fotmob_fixture_says_no_365_game_was_proved(self):
        # Owner 2026-12-18 (parent 02:42): the ban is off, so the sentence may not claim one. The fact it states is
        # that this build proved no 365 game for the fixture and reads no source that states the numbers.
        why = feed.player_stats_absence_reason(MK, True, set())
        self.assertTrue(why.startswith('no_365_id:'), why)
        self.assertNotIn('not a permitted source', why)
        self.assertNotIn('fotmob_source_banned', why)
        self.assertNotIn('outside_resolver_days', why)

    def test_a_day_the_resolver_never_carried_says_so(self):
        why = feed.player_stats_absence_reason(MK, False, {'2026-12-04', '2026-12-06'})
        self.assertTrue(why.startswith('outside_resolver_days:'), why)
        self.assertIn('2026-12-05', why)

    def test_a_day_it_read_without_proving_a_game_says_so(self):
        why = feed.player_stats_absence_reason(MK, False, {'2026-12-05'})
        self.assertTrue(why.startswith('no_365_id:'), why)

    def test_the_fotmob_sentence_wins_over_the_day_split(self):
        # a fixture carried by FotMob is named as such whether or not the resolver also never looked at the day
        self.assertTrue(feed.player_stats_absence_reason(MK, True, {'2026-12-05'}).startswith(
            'no_365_id:'))
        self.assertIn('carried by FotMob', feed.player_stats_absence_reason(MK, True, set()))
        self.assertTrue(feed.player_stats_absence_reason(MK, True, set()).startswith(
            'no_365_id:'))

    def test_all_three_are_current_wording(self):
        for why in (feed.player_stats_absence_reason(MK, True, set()),
                    feed.player_stats_absence_reason(MK, False, set()),
                    feed.player_stats_absence_reason(MK, False, {'2026-12-05'})):
            self.assertTrue(feed.reason_is_current_wording('player_stats', why), why)


if __name__ == '__main__':
    unittest.main()
