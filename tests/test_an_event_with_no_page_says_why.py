#!/usr/bin/env python3
"""An event with no page says on itself why it has none.

2026-12-10: 451 events in the served file carry `source_urls: []` and nothing else - 189 goals, 175
substitutions, 87 cards - all from the live-ticks detail feed. An empty list reads as "missing source" and gets
worked on again; the truth is that this read has no page. The 365scores match page is not lent to them: a goal
read off the live ticks was never on that page, and the builder's own backfill already refuses it for that reason.
"""
import importlib.util
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

_spec = importlib.util.spec_from_file_location('build_match_events', os.path.join(ROOT, 'scripts',
                                                                                  'build_match_events.py'))
B = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(B)


def ev(**kw):
    e = {'type': 'goal', 'state': 'live_ticks_365', 'source_urls': []}
    e.update(kw)
    return e


class AnEmptyListSaysWhy(unittest.TestCase):
    def test_a_live_ticks_event_says_the_read_has_no_page(self):
        e = ev()
        B.mark_events_without_a_page([{'events': [e]}])
        self.assertEqual(e['source_urls_state'], 'no_page_in_this_read')
        self.assertEqual(e['source_urls_reason'], 'live_ticks_detail_feed_carries_no_page')

    def test_an_event_with_a_page_is_not_touched(self):
        e = ev(state='confirmed', source_urls=[{'url': 'https://x/1', 'read_at_utc': 't'}])
        B.mark_events_without_a_page([{'events': [e]}])
        self.assertNotIn('source_urls_state', e)

    def test_an_event_the_builder_left_blank_is_our_gap_not_the_sources(self):
        e = ev(state=None)
        B.mark_events_without_a_page([{'events': [e]}])
        self.assertEqual(e['source_urls_state'], 'not_recorded_by_the_builder')
        self.assertNotIn('source_urls_reason', e, 'no reason is known, so none is claimed')

    def test_the_counts_are_two_numbers_not_one(self):
        c = B.mark_events_without_a_page([{'events': [ev(), ev(), ev(state=None)]}])
        self.assertEqual(c, {'no_page_in_this_read': 2, 'not_recorded_by_the_builder': 1})

    def test_a_row_with_no_events_is_fine(self):
        self.assertEqual(B.mark_events_without_a_page([{}, {'events': None}]),
                         {'no_page_in_this_read': 0, 'not_recorded_by_the_builder': 0})

    def test_the_live_ticks_event_is_never_given_the_match_page(self):
        # the guard that matters: a page that did not print the value does not become its source
        e = ev()
        B.mark_events_without_a_page([{'events': [e]}])
        self.assertFalse(e['source_urls'], 'the 365scores match page is not lent to a live-ticks goal')


if __name__ == '__main__':
    unittest.main()
