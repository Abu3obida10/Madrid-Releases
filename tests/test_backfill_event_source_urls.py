#!/usr/bin/env python3
"""A `confirmed` goal must name the page it was read from.

Owner 2026-12-10 (parent 01:24): 108 goal events in the served `match_events.json` carried `state: confirmed` with
`source_urls: []` - the strongest word in the file on a value with no page behind it. The page was never missing:
the event names its source, the row carries the 365 game id, the row carries the read time. These tests hold the
fill, and hold the cases where it must refuse.
"""
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'scripts'))

import build_match_events as bme  # noqa: E402


def event(**kw):
    ev = {'type': 'goal', 'minute': 26, 'team': 'home', 'player_ar': 'حفيظ', 'state': 'confirmed',
          'source': '365scores', 'source_urls': []}
    ev.update(kw)
    return ev


def row(**kw):
    r = {'match_key': '2026-12-06|20:00|ys:9906|ys:8603', 'game_id_365': 4750769,
         'read_at_utc': '2026-12-08T19:23:14Z', 'events': [event()]}
    r.update(kw)
    return r


class ItFillsThePageTheRowAlreadyHolds(unittest.TestCase):
    def test_a_confirmed_365_goal_gets_the_page_its_game_id_names(self):
        r = row()
        n = bme.backfill_event_source_urls([r])
        self.assertEqual(n, 1)
        urls = r['events'][0]['source_urls']
        self.assertEqual(len(urls), 1)
        self.assertEqual(urls[0]['url'], 'https://www.365scores.com/ar/football/match/4750769')
        self.assertEqual(urls[0]['read_at_utc'], '2026-12-08T19:23:14Z')
        self.assertEqual(urls[0]['source'], '365scores')

    def test_the_url_is_the_one_the_builder_writes_for_a_fresh_event(self):
        r = row()
        bme.backfill_event_source_urls([r])
        self.assertEqual(r['events'][0]['source_urls'][0]['url'], bme.GAME_PAGE % 4750769)

    def test_every_event_of_the_row_is_filled_not_only_the_first(self):
        r = row(events=[event(minute=5), event(minute=60, team='away'), event(minute=88)])
        self.assertEqual(bme.backfill_event_source_urls([r]), 3)
        self.assertTrue(all(e['source_urls'] for e in r['events']))


class ItRefusesWhatItCannotBack(unittest.TestCase):
    def test_an_event_from_another_lane_is_left_unwitnessed(self):
        r = row(events=[event(state='live_ticks_365', source=None)])
        self.assertEqual(bme.backfill_event_source_urls([r]), 0)
        self.assertEqual(r['events'][0]['source_urls'], [])

    def test_a_row_with_no_game_id_fills_nothing(self):
        r = row(game_id_365=None)
        self.assertEqual(bme.backfill_event_source_urls([r]), 0)
        self.assertEqual(r['events'][0]['source_urls'], [])

    def test_a_row_with_no_read_time_fills_nothing(self):
        r = row(read_at_utc=None)
        self.assertEqual(bme.backfill_event_source_urls([r]), 0)
        self.assertEqual(r['events'][0]['source_urls'], [])

    def test_an_event_that_already_names_a_page_is_not_touched(self):
        kept = [{'url': 'https://example.test/page', 'read_at_utc': '2026-12-09T00:00:00Z', 'source': '365scores'}]
        r = row(events=[event(source_urls=list(kept))])
        self.assertEqual(bme.backfill_event_source_urls([r]), 0)
        self.assertEqual(r['events'][0]['source_urls'], kept)

    def test_a_row_with_no_events_is_harmless(self):
        self.assertEqual(bme.backfill_event_source_urls([{'match_key': 'k', 'game_id_365': 1}]), 0)


class TheServedFileIsWhatItSays(unittest.TestCase):
    """The measurement the fix was written against, re-run on a saved copy when one is present."""

    def test_every_confirmed_goal_has_a_page_after_the_fill(self):
        path = os.environ.get('MATCH_EVENTS_JSON')
        if not path or not os.path.exists(path):
            self.skipTest('no saved match_events.json to measure')
        doc = json.load(open(path, encoding='utf-8'))

        def unwitnessed_365(d):
            # every event the 365 read produced, not only the goals: a card with no page behind it is the same
            # defect, and the fill is written for the event, not for one of its types.
            return [g for m in d.get('matches') or [] for g in (m.get('events') or [])
                    if not g.get('source_urls') and g.get('source') == '365scores']

        before = unwitnessed_365(doc)
        filled = bme.backfill_event_source_urls(doc.get('matches') or [])
        self.assertEqual(filled, len(before))
        self.assertEqual(unwitnessed_365(doc), [])


if __name__ == '__main__':
    unittest.main()
