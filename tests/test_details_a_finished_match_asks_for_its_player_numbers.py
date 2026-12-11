#!/usr/bin/env python3
"""A finished match with no player block now asks for one, and says why when no read is possible.

Owner 2026-12-11 (parent): 554 finished documents carry a complete header, no `player_stats` block and no reason. The
cause is in `needs_365`, which asked about `venue`, `referee` and `round` and never about the player numbers that ride
in the same read - so a finished match with nothing missing had no reason to read, and its numbers were never asked
for. 56 of the 554 carry a proved 365 id; the other 498 get a written reason instead of silence.

Owner 2026-12-11 (second round): the written reason alone would have frozen 349 of those rows in a permanent claim -
their header is complete, so with the reason written nothing asked again, and a row the resolver proves a game for next
week would keep saying "no source". The derived sentences therefore keep the row asking, and a row that gains a proved
game is read again and its sentence replaced by the block or by a reason a read wrote.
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

    def test_every_sentence_a_row_can_carry_keeps_it_asking(self):
        sentences = [feed.player_stats_absence_reason('2026-12-01|17:00|ys:1|ys:2', fot, days)
                     for fot, days in ((True, ()), (False, ()), (False, ('2026-12-01',)))]
        sentences += ['read_failed (365, timeout): the 365 game could not be read',
                      'the 365 game names الفيصلي x الخليج, not this fixture',
                      'the 365 game finished and states no per-player numbers for this match']
        for sentence in sentences:
            self.assertTrue(feed.needs_365(a_doc(absent={'player_stats': sentence})), sentence)

    def test_a_row_with_a_proved_game_in_its_own_provenance_is_read_again(self):
        """Owner 2026-12-11: 92 rows carry the game id in their own provenance and no player block.

        The same 365 reply that gave the row its venue and its referee carries the per-player numbers, so this is
        the plainest case of numbers that were in hand and never read. The header is complete, the row carries a
        written reason, and it still has to be read.
        """
        doc = a_doc(absent={'player_stats': 'no_365_id: the resolver read this day and proved no 365 game'})
        self.assertTrue(feed.needs_365(doc))
        prev = a_doc(venue={'name_ar': 'استاد',
                            'provenance': {'name_ar': {
                                'source_url': 'https://webws.365scores.com/web/game/?gameId=4886692'}}})
        fid, where = feed.id_for_read({'match_key': doc['match_key']}, {}, prev)
        self.assertEqual((fid, where), (4886692, 'provenance'))
        self.assertTrue(feed.needs_365(doc, prev))

    def test_the_read_lands_and_the_row_stops_asking(self):
        doc = a_doc(absent={'player_stats': 'no_365_id: the resolver read this day and proved no 365 game'},
                    player_stats={'types': {'goals': 27}})
        self.assertFalse(feed.needs_365(doc))

    def test_a_match_that_has_not_finished_is_left_alone(self):
        doc = a_doc(status='not_started')
        self.assertFalse(feed.needs_365(doc))

    def test_a_missing_header_still_asks_first(self):
        doc = a_doc(status='not_started', venue=None)
        self.assertTrue(feed.needs_365(doc))


class TheDerivedSentenceIsRecomputedEveryCycle(unittest.TestCase):
    """Owner 2026-12-11: the sentence is this cycle's account of the resolver, so it is not kept once written."""

    def test_a_derived_sentence_is_rewritten_when_the_resolver_moves(self):
        mk = '2026-11-30|14:30|ys:120233|ys:6709'
        before = feed.player_stats_absence_reason(mk, False, ())
        self.assertTrue(before.startswith('outside_resolver_days:'), before)
        self.assertTrue(feed.player_stats_reason_is_derived(before))
        after = feed.player_stats_absence_reason(mk, False, ('2026-11-30',))
        self.assertTrue(after.startswith('no_365_id:'), after)
        self.assertNotEqual(before, after)

    def test_a_sentence_a_read_wrote_is_not_derived(self):
        for sentence in ('read_failed (365, timeout): the 365 game could not be read',
                         'the 365 game names الفيصلي x الخليج, not this fixture',
                         'not_played_yet: the 365 game has not finished'):
            self.assertFalse(feed.player_stats_reason_is_derived(sentence), sentence)

    def test_every_sentence_the_builder_derives_is_recognised(self):
        for has_fotmob, days in ((True, ()), (False, ()), (False, ('2026-12-01',))):
            sentence = feed.player_stats_absence_reason('2026-12-01|17:00|ys:1|ys:2', has_fotmob, days)
            self.assertTrue(feed.player_stats_reason_is_derived(sentence), sentence)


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
