#!/usr/bin/env python3
"""A postponed fixture the centre states no kickoff for is published, not filed as unread.

`not_indexed` filed it under "the fixture is postponed and no new date has been announced", so the index carried
no row for it and the screen had nothing to say about a fixture the centre publishes. The row states the centre's
own facts instead: its date, `status: postponed`, `kickoff_time_unknown: true`, the reason the centre recorded and
where that reason came from - and no clock, because there is none.

The key shape itself is not re-tested here: `tests/test_feed_gate_key_shapes.py` already pins that the gate accepts
`postponed|ys:HOME|ys:AWAY` on exactly these fields.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import build_match_details_feed as feed  # noqa: E402

POSTPONED_KEY = 'postponed|ys:7866|ys:207873'


def centre_row(**over):
    rec = {'match_key': POSTPONED_KEY, 'status': 'postponed', 'kickoff_utc': None,
           'kickoff_time_unknown': True, 'date': '2026-12-08',
           'competition_ar': 'دوري جنوب إفريقيا الممتاز', 'competition_full_ar': None,
           'home_ar': 'أورلاندو بايرتس', 'away_ar': 'ستيلينبوش', 'home_team_id': 7866,
           'away_team_id': 207873, 'score': None,
           'postponed_reason_ar': 'تأجيل المباراة من المصدر قبل انطلاقها', 'postponed_source_label': 'المصدر',
           'postponed_source_url': 'https://example.invalid/match', 'postponed_source_date': '2026-12-07',
           'postponed_recorded_at': '2026-12-07T18:00:00Z'}
    rec.update(over)
    return rec


class ThePostponedRowStatesWhatTheCentreStates(unittest.TestCase):
    def test_the_row_carries_the_centre_date_and_no_clock(self):
        doc, row = feed.postponed_row(centre_row(), 'دوري جنوب إفريقيا الممتاز')
        self.assertIsNone(doc['kickoff_utc'])
        self.assertIsNone(row['kickoff_utc'])
        self.assertEqual(doc['date'], '2026-12-08')
        self.assertEqual(row['date'], '2026-12-08')
        self.assertIs(doc['kickoff_time_unknown'], True)
        self.assertIs(row['kickoff_time_unknown'], True)
        self.assertEqual(doc['status'], 'postponed')
        # no field invents a clock for a fixture that has none
        for name in ('kickoff_local', 'kickoff_time', 'kickoff_cairo', 'time'):
            self.assertNotIn(name, doc)

    def test_the_reason_and_its_source_are_copied_verbatim_under_the_names_the_screen_reads(self):
        # the screen parses postponed_reason_ar / postponed_source_label / postponed_source_url flat off the row
        # (`data/LiveMatch.kt:700-702`), so a nested spelling is a page that shows a state with no reason under it
        rec = centre_row()
        doc, _row = feed.postponed_row(rec, 'دوري جنوب إفريقيا الممتاز')
        self.assertEqual(doc['postponed_reason_ar'], rec['postponed_reason_ar'])
        self.assertEqual(doc['postponed_source_label'], rec['postponed_source_label'])
        self.assertEqual(doc['postponed_source_url'], rec['postponed_source_url'])
        self.assertNotIn('postponed', doc)

    def test_a_row_with_no_source_url_gets_no_made_up_one(self):
        rec = centre_row(postponed_source_url=None)
        doc, _row = feed.postponed_row(rec, 'دوري جنوب إفريقيا الممتاز')
        self.assertNotIn('postponed_source_url', doc)
        self.assertEqual(doc['postponed_source_label'], rec['postponed_source_label'])

    def test_every_block_is_absent_with_a_reason(self):
        doc, row = feed.postponed_row(centre_row(), 'دوري جنوب إفريقيا الممتاز')
        self.assertEqual(set(doc['absent']), set(feed.HAS_FIELDS))
        self.assertEqual(set(row['absent']), set(feed.HAS_FIELDS))
        self.assertEqual({v for v in doc['absent'].values()}, {'not_probed'})
        self.assertIs(doc['probed'], False)
        self.assertIs(doc['index_only'], True)


class OnlyTheStatedCaseIsThisCase(unittest.TestCase):
    def test_all_three_facts_are_required(self):
        self.assertTrue(feed.is_postponed_without_time(centre_row()))
        self.assertFalse(feed.is_postponed_without_time(centre_row(kickoff_time_unknown=None)))
        self.assertFalse(feed.is_postponed_without_time(centre_row(status='not_started')))
        self.assertFalse(feed.is_postponed_without_time(centre_row(date=None)))
        self.assertFalse(feed.is_postponed_without_time(centre_row(kickoff_utc='2026-12-08T18:00:00Z')))


class TheHoldLetsThePostponedKeyThrough(unittest.TestCase):
    def test_the_postponed_key_is_not_held(self):
        _doc, row = feed.postponed_row(centre_row(), 'دوري جنوب إفريقيا الممتاز')
        self.assertFalse(feed.holds_out(POSTPONED_KEY, row))

    def test_a_key_whose_time_is_na_is_published_with_the_time_unknown(self):
        # The centre publishes this shape itself: `NA` in the time field, `kickoff_utc: null`, and the app draws
        # the fixture. Holding it out here left five fixtures the centre carries with a file on disk and no row to
        # reach it, which is the same silence the postponed key was let through to end.
        row = {'status': 'not_started', 'kickoff_time_unknown': True}
        self.assertFalse(feed.holds_out('2027-01-08|NA|ys:102049|ys:101745', row))
        self.assertTrue(row['kickoff_time_unknown'])

    def test_a_dated_key_is_never_held(self):
        self.assertFalse(feed.holds_out('2026-12-09|20:00|ys:9825|ys:8633', {}))

    def test_a_postponed_key_without_the_second_fact_is_held(self):
        self.assertTrue(feed.holds_out(POSTPONED_KEY, {'status': 'postponed'}))


class TheGhostGuardKeepsTheRowOnItsOwnDate(unittest.TestCase):
    def test_the_row_survives_on_the_date_it_publishes(self):
        _doc, row = feed.postponed_row(centre_row(), 'دوري جنوب إفريقيا الممتاز')
        index_rows = {POSTPONED_KEY: row}
        centre = [{'match_key': POSTPONED_KEY, 'home_team_id': 7866, 'away_team_id': 207873,
                   'date': '2026-12-08', 'home_ar': row['home_ar'], 'away_ar': row['away_ar']}]
        dropped, _missing = feed.settle_ghosts(centre, index_rows, [POSTPONED_KEY])
        self.assertEqual(dropped, {})
        self.assertIn(POSTPONED_KEY, index_rows)

    def test_without_its_date_the_row_is_dropped_as_a_ghost(self):
        # this is why the date is published: the guard reads it first, and the key's first field is the word
        _doc, row = feed.postponed_row(centre_row(), 'دوري جنوب إفريقيا الممتاز')
        row.pop('date')
        index_rows = {POSTPONED_KEY: row}
        centre = [{'match_key': POSTPONED_KEY, 'home_team_id': 7866, 'away_team_id': 207873,
                   'date': '2026-12-08', 'home_ar': row['home_ar'], 'away_ar': row['away_ar']}]
        dropped, _missing = feed.settle_ghosts(centre, index_rows, [POSTPONED_KEY])
        self.assertIn(POSTPONED_KEY, dropped)
        self.assertNotIn(POSTPONED_KEY, index_rows)


if __name__ == '__main__':
    unittest.main()
