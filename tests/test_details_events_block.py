#!/usr/bin/env python3
"""What happened in the match reaches the document, from the events lane's own row for that fixture.

The events lane publishes a row per fixture and the details document published none of it: a card with lineups and
channels could not say what happened. These pin the tie by the fixture's own key, the minute and side each event
keeps, the state that says one source carried it, the fixture the file does not carry, and the empty list that is
a stated fact rather than a missing block.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import build_match_details_feed as feed  # noqa: E402

KEY = '2026-12-10|18:00|ys:101752|ys:101745'


def event(**over):
    e = {'type': 'goal', 'minute': 15, 'team': 'home', 'player_ar': 'محمود صلاح',
         'assist_ar': None, 'state': 'single_source_filgoal_only'}
    e.update(over)
    return e


EVENTS = {'updated_at': '2026-12-10T09:36:49Z', 'matches': [
    {'match_key': KEY, 'read_at_utc': '2026-12-10T09:30:00Z',
     'events': [event(), event(type='yellow_card', minute=33, team='away', player_ar='لاعب تاني')],
     'ft_scorers': [{'team': 'home', 'player_ar': 'محمود صلاح', 'minutes': [15]}]}]}


def fixture(**over):
    rec = {'match_key': KEY, 'home_ar': 'غزل المحلة', 'away_ar': 'الأهلي المصري'}
    rec.update(over)
    return rec


class EventsBlock(unittest.TestCase):
    def test_the_row_is_tied_by_the_fixtures_own_key(self):
        block, why = feed.events_block(fixture(), EVENTS)
        self.assertIsNone(why)
        self.assertEqual(len(block['events']), 2)

    def test_each_event_keeps_its_minute_side_man_and_state(self):
        block, _ = feed.events_block(fixture(), EVENTS)
        first = block['events'][0]
        self.assertEqual(first['type'], 'goal')
        self.assertEqual(first['minute'], 15)
        self.assertEqual(first['side'], 'home')
        self.assertEqual(first['player_ar'], 'محمود صلاح')
        self.assertEqual(first['state'], 'single_source_filgoal_only')

    def test_a_legacy_key_still_finds_the_row(self):
        legacy = {'updated_at': 'x', 'matches': [
            {'match_key': '2026-12-10|NA|ys:101752|ys:101745', 'legacy_keys': [KEY],
             'events': [event()], 'read_at_utc': 'y'}]}
        block, why = feed.events_block(fixture(), legacy)
        self.assertIsNone(why)
        self.assertEqual(len(block['events']), 1)

    def test_a_fixture_the_file_does_not_carry_publishes_nothing_and_says_so(self):
        block, why = feed.events_block(fixture(match_key='2026-12-10|18:00|ys:1|ys:2'), EVENTS)
        self.assertIsNone(block)
        # 2026-12-14 (parent 13:58 Cairo): the sentence named a fact about a file, not about the match, and a
        # screen printing it said «no events» over a document that carries four goals. It names the file, its row
        # count and its own read stamp now, so the reason says which fact is missing.
        self.assertTrue(why.startswith('no_match_events_row_for_this_fixture: match_events.json carries no row'),
                        why)
        self.assertIn('row(s) in the file, updated_at', why)
        self.assertIn(str(len(EVENTS['matches'])), why)

    def test_an_empty_event_list_is_published_as_the_fact_the_file_states(self):
        empty = {'updated_at': 'x', 'matches': [{'match_key': KEY, 'events': [], 'read_at_utc': 'y'}]}
        block, why = feed.events_block(fixture(), empty)
        self.assertIsNone(why)
        self.assertEqual(block['events'], [])

    def test_the_full_time_scorers_travel_beside_the_events(self):
        block, _ = feed.events_block(fixture(), EVENTS)
        self.assertEqual(block['full_time_scorers'][0]['player_ar'], 'محمود صلاح')
        self.assertEqual(block['full_time_scorers'][0]['minutes'], [15])

    def test_detail_source_names_the_file_its_build_time_and_the_rows_read_time(self):
        block, _ = feed.events_block(fixture(), EVENTS)
        self.assertEqual(block['detail_source']['file'], 'match_events.json')
        self.assertEqual(block['detail_source']['file_updated_at'], '2026-12-10T09:36:49Z')
        self.assertEqual(block['detail_source']['value_read_at_utc'], '2026-12-10T09:30:00Z')


if __name__ == '__main__':
    unittest.main()
