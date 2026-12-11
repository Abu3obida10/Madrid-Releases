#!/usr/bin/env python3
"""A finished match with no player block now asks for one, and says why when no read is possible.

Owner 2026-12-11 (parent): 554 finished documents carry a complete header, no `player_stats` block and no reason. The
cause is in `needs_365`, which asked about `venue`, `referee` and `round` and never about the player numbers that ride
in the same read - so a finished match with nothing missing had no reason to read, and its numbers were never asked
for. 56 of the 554 carry a proved 365 id; the other 498 get a written reason instead of silence.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_match_details_feed as feed  # noqa: E402


def a_doc(**over):
    doc = {
        'match_key': '2026-12-01|17:00|ys:1|ys:2',
        'status': 'finished',
        'venue': {'name_ar': 'استاد'},
        'referee': {'name_ar': 'حكم'},
        'round': {'name_ar': 'الجولة'},
        'kickoff_utc': '2026-12-01T17:00:00Z',
    }
    doc.update(over)
    return doc


class AFinishedMatchWithACompleteHeaderStillAsksForItsPlayers(unittest.TestCase):
    def test_it_asks_even_though_the_header_is_complete(self):
        self.assertTrue(feed.needs_365(a_doc()))

    def test_it_stops_asking_once_the_block_is_there(self):
        doc = a_doc(player_stats={'types': {}})
        self.assertFalse(feed.needs_365(doc))

    def test_it_stops_asking_once_the_reason_is_written(self):
        doc = a_doc(absent={'player_stats': 'no_365_id: nothing proved one'})
        self.assertFalse(feed.needs_365(doc))

    def test_a_match_that_has_not_finished_is_left_alone(self):
        doc = a_doc(status='not_started')
        self.assertFalse(feed.needs_365(doc))

    def test_a_missing_header_still_asks_first(self):
        doc = a_doc(status='not_started', venue=None)
        self.assertTrue(feed.needs_365(doc))


class TheTwoNewSentencesAreCurrentWording(unittest.TestCase):
    def test_the_sentences_this_change_writes_are_recognised_as_current(self):
        for sentence in ('no_365_id: the resolver read this day and proved no 365 game',
                         'outside_resolver_days: the id resolver carries no fixture for 2026-11-30 at all'):
            self.assertTrue(feed.reason_is_current_wording('player_stats', sentence))

    def test_an_older_sentence_is_still_not_current(self):
        self.assertFalse(feed.reason_is_current_wording(
            'player_stats', 'the game this fixture resolved to states no per-player numbers'))


if __name__ == '__main__':
    unittest.main()
