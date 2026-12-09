#!/usr/bin/env python3
"""A field whose absence IS the state must not stop the row.

Owner 2026-12-09 07:51 Cairo (parent): "الـ١٩١ صف بيتجمّدوا لأن البيانات اتحسّنت". `mark_unwitnessed_goals` pops
`goals_witness` the moment a goals block names a page, so the better build looked like a build that had lost a
field: `note_nested` named the two paths in `stopped.fields`, the row stopped, and the last published version - the
unwitnessed goals block - stood. On the 2026-12-09 05:33Z index that was 191 rows, 190 of them finished matches.

What is still a loss and still stops the row: `score`, `status`, `status_365.*`, `goals`, and for now `venue` and
`referee.name_latin` (parent narrowed the change to the two marks; the venue item opens separately).
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

import build_match_details_feed as b  # noqa: E402


class WhatCountsAsALoss(unittest.TestCase):
    def test_a_mark_that_is_popped_when_the_block_improves_is_not_a_loss(self):
        self.assertFalse(b.is_loss('goals_witness'))
        self.assertFalse(b.is_loss('goals_witness.state'))
        self.assertFalse(b.is_loss('goals_witness.rule'))

    def test_the_first_read_note_is_not_a_loss(self):
        self.assertFalse(b.is_loss('first_read.why'))

    def test_the_four_fields_that_mean_something_is_broken_still_are(self):
        for path in ('score', 'status', 'goals'):
            self.assertTrue(b.is_loss(path), path)

    def test_a_field_that_goes_because_the_cycle_read_another_source_is_not_a_loss(self):
        # `status_365` is written only from the 365 game object; a filgoal read leaves it gone and the centre's
        # `status` - the field the screen draws - is still fresh.
        for path in ('status_365', 'status_365.value', 'status_365.status_id'):
            self.assertFalse(b.is_loss(path), path)

    def test_the_centre_status_is_a_different_field_and_still_stops(self):
        self.assertTrue(b.is_loss('status'))
        self.assertFalse(b.is_loss('status_365.value'))

    def test_venue_and_a_latin_referee_name_are_still_a_loss_this_pass(self):
        # parent 07:51: one change, one measurement. These leave `gone` in a separate pass, not this one.
        for path in ('venue', 'venue.capacity', 'venue.country_code', 'referee.name_latin', 'stats'):
            self.assertTrue(b.is_loss(path), path)

    def test_no_path_is_never_a_loss(self):
        self.assertFalse(b.is_loss(''))
        self.assertFalse(b.is_loss(None))


class TheStopIsWithheld(unittest.TestCase):
    def test_a_goals_block_that_became_witnessed_publishes(self):
        prev = {'goals': {'rows': [{'minute': 12}]},
                'goals_witness': {'state': 'none', 'rule': 'no row names a page'}}
        doc = {'goals': {'rows': [{'minute': 12}]}}
        gone = b.note_nested(doc, prev)
        self.assertEqual(gone, ['goals_witness.rule', 'goals_witness.state'])
        self.assertNotIn('stopped', doc)
        # the removal is still recorded, and still explained where the gate reads a field's state
        self.assertEqual(doc['dropped']['fields'], ['goals_witness.rule', 'goals_witness.state'])
        self.assertIn('goals_witness.rule', doc['absent'])
        self.assertIn('goals_witness.state', doc['absent'])

    def test_a_lost_score_still_stops_the_row(self):
        doc = {'goals': {'rows': []}}
        b.note_nested(doc, {'goals': {'rows': []}, 'score': {'home': 1, 'away': 0}})
        self.assertEqual(doc['stopped']['fields'], ['score.away', 'score.home'])

    def test_a_row_that_lost_a_mark_and_a_score_stops_for_the_score_only(self):
        prev = {'score': {'home': 1}, 'first_read': {'why': 'first read of the day'}}
        doc = {}
        b.note_nested(doc, prev)
        self.assertEqual(doc['stopped']['fields'], ['score.home'])
        self.assertEqual(doc['dropped']['fields'], ['first_read.why', 'score.home'])

    def test_the_top_level_pass_withholds_the_same_paths(self):
        doc = {'absent': {'first_read': 'no source read this cycle states it', 'status': 'same'}}
        stopped, allowed = b.note_dropped(doc, {'has': {'first_read': True, 'status': True}})
        self.assertEqual(stopped, ['status'])
        self.assertEqual(allowed, [])
        self.assertEqual(doc['dropped']['fields'], ['first_read', 'status'])

    def test_the_365_status_is_not_written_at_all(self):
        # owner 2026-12-09: the field was built, shipped and read by nothing; the writer is gone, so it can never
        # come back as a stop. The centre's `status` is still filled from the same read.
        doc = {'home_ar': 'الأهلي المصري', 'away_ar': 'الزمالك'}
        game = {'_read_at_utc': '2026-12-09T05:00:00Z',
                'game': {'homeCompetitor': {'name': 'الأهلي المصري'},
                         'awayCompetitor': {'name': 'الزمالك'},
                         'statusText': 'لم تبدأ', 'statusId': 3}}
        b.fill_from_365(doc, game, 12345)
        self.assertNotIn('status_365', doc)
        self.assertEqual(doc.get('status'), 'لم تبدأ')

    def test_a_row_whose_only_stop_is_a_source_swap_publishes(self):
        prev = {'status_365': {'value': 'لم تبدأ', 'status_id': 1}, 'goals': {'rows': []}}
        doc = {'goals': {'rows': []}}
        gone = b.note_nested(doc, prev)
        self.assertEqual(gone, ['status_365.status_id', 'status_365.value'])
        self.assertNotIn('stopped', doc)
        self.assertEqual(doc['dropped']['fields'], ['status_365.status_id', 'status_365.value'])
        self.assertIn('status_365.value', doc['absent'])

    def test_a_row_whose_stop_is_only_a_mark_has_no_stop_block(self):
        row = b.stopped_row({'has': {'goals': True}},
                            {'fields': ['goals_witness.rule', 'goals_witness.state'], 'reason': 'x'}, {})
        self.assertNotIn('stopped', row)


if __name__ == '__main__':
    unittest.main()
