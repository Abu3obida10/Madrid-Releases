#!/usr/bin/env python3
"""Every kickoff says, on its own row, what record it rests on and whether a table ever judged it.

Owner 2026-12-08 (parent 08:09): kept/unchecked lived in the build log only, so a row the competition's table checked
and a row no table covers were identical in the served file - a distinction a reader cannot make is a distinction that
does not exist. And kickoff_source existed on the five hand-settled rows only, so the feed could not say what record any
other time rested on. These tests hold both on the row, and hold the rule that the table is a filter and never a source
of a time: a refused time is removed, never replaced by one the table plays.
"""
import datetime as dt
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'scripts'))

import kickoff_policy as K  # noqa: E402

NOW = dt.datetime(2026, 12, 8, 6, 0, tzinfo=dt.timezone.utc)
# The shape load_slots() returns: a set of times, datetimes for the window, a day rule. Built by hand here so a
# test fails on the policy rather than on a fixture file.
SLOTS = {'الدوري الإسباني': [{'utc': {'13:00', '15:15', '17:30', '20:00'},
                              'lo': dt.datetime(2026, 10, 1, tzinfo=dt.timezone.utc),
                              'hi': dt.datetime(2027, 6, 30, tzinfo=dt.timezone.utc), 'days': 'any',
                              'evidence': {'source_url': 'https://example.test/slots'}}]}


def row(**over):
    rec = {'match_key': '2026-12-20|17:30|ys:1|ys:2', 'date': '2026-12-20',
           'competition_ar': 'الدوري الإسباني', 'kickoff_utc': '2026-12-20T17:30:00Z',
           'status': 'not_started', 'source_url': 'https://example.test/match/1',
           'read_at_utc': '2026-12-07T22:00:00Z'}
    rec.update(over)
    return rec


def run(rec, slots=SLOTS, pins=None):
    K.apply([rec], slots, pins or {}, NOW)
    return rec


class TheVerdictLandsOnTheRow(unittest.TestCase):
    def test_a_time_the_table_plays_is_kept_on_the_row(self):
        rec = run(row())
        self.assertEqual(rec['kickoff_slot_state'], K.SLOT_KEPT)

    def test_a_competition_with_no_table_says_no_table(self):
        # Owner 2026-12-08 (parent 08:13): "no table exists" is a fact about the competition and can never be checked
        # this way; "a table exists but not for this date" is a fact about the row. One word for both let the second
        # be read as "nobody bothered".
        rec = run(row(competition_ar='كأس الكونفيدرالية'))
        self.assertEqual(rec['kickoff_slot_state'], K.SLOT_NO_TABLE)

    def test_a_table_that_does_not_cover_this_date_is_unchecked_on_the_row(self):
        rec = run(row(date='2027-08-01', kickoff_utc='2027-08-01T17:30:00Z',
                      match_key='2027-08-01|17:30|ys:1|ys:2'))
        self.assertEqual(rec['kickoff_slot_state'], K.SLOT_UNCHECKED)

    def test_the_build_reports_the_two_reasons_separately(self):
        counts = K.apply([row(competition_ar='كأس الكونفيدرالية')], SLOTS, {}, NOW)
        self.assertEqual(counts['no_table'], 1)

    def test_a_played_fixture_is_never_judged_by_the_table(self):
        rec = run(row(status='finished'))
        self.assertEqual(rec['kickoff_slot_state'], K.SLOT_NOT_CHECKED_PLAYED)
        self.assertEqual(rec['kickoff_utc'], '2026-12-20T17:30:00Z')

    def test_a_row_with_no_time_says_so(self):
        rec = run(row(kickoff_utc=None))
        self.assertEqual(rec['kickoff_slot_state'], K.SLOT_NO_TIME)
        # Owner 2026-12-09 (parent, 12:27): null read as "a time nobody can source" when it meant "no time to
        # source". The field now names the second, and `unrecorded` keeps the first.
        self.assertEqual(rec['kickoff_source_kind'], K.KIND_NO_TIME)


class TheTableFiltersAndNeverSupplies(unittest.TestCase):
    def test_a_refused_time_stays_and_nothing_is_taken_from_the_table(self):
        # A time the table does not list is the source's time, published, with the slot flagged. The row takes
        # nothing from the table: the table is not a source of times, and the flag is the only thing it adds.
        rec = run(row(kickoff_utc='2026-12-20T15:00:00Z'))
        self.assertEqual(rec['kickoff_slot_state'], K.SLOT_UNUSUAL)
        self.assertEqual(rec['kickoff_utc'], '2026-12-20T15:00:00Z')   # the published time stays
        self.assertIs(rec['kickoff_slot_unusual'], True)
        self.assertNotIn('kickoff_state', rec)          # no disagreement to report: nothing conflicted
        self.assertEqual(rec['kickoff_source_time'], '2026-12-20T15:00:00Z')  # the claim, not a read time
        self.assertEqual(rec['kickoff_conflict']['why'], 'impossible_slot')
        self.assertNotIn('17:30', str(rec['kickoff_utc']))        # and nothing taken from the table

    def test_a_row_with_no_time_is_never_given_one_from_the_table(self):
        rec = run(row(kickoff_utc=None))
        self.assertIsNone(rec['kickoff_utc'])


class TheRowNamesItsSource(unittest.TestCase):
    def test_the_rows_own_read_is_written_on_the_row(self):
        rec = run(row())
        self.assertEqual(rec['kickoff_source_kind'], K.KIND_OWN_READ)
        self.assertEqual(rec['kickoff_source'], 'https://example.test/match/1')
        self.assertEqual(rec['kickoff_source_read_at'], '2026-12-07T22:00:00Z')

    def test_a_time_with_no_read_behind_it_says_unrecorded(self):
        rec = run(row(source_url=None, read_at_utc=None))
        self.assertEqual(rec['kickoff_source_kind'], K.KIND_UNRECORDED)
        self.assertIsNone(rec.get('kickoff_source'))
        self.assertIsNone(rec.get('kickoff_source_read_at'))

    def test_a_pinned_correction_keeps_the_page_that_settled_it(self):
        # 2026-12-09 (parent): a pin names its fixture by its sides and date; its old key is not an identity
        pins = {'corrections': [{'kickoff_utc': '2026-12-20T20:00:00Z',
                                 'home_team_id': 1, 'away_team_id': 2, 'date': '2026-12-20',
                                 'match_key_before': '2026-12-20|17:30|ys:1|ys:2',
                                 'evidence': {'source_url': 'https://club.test/nota'},
                                 'note_ar': 'النادي أعلن'}]}
        rec = run(row(home_team_id=1, away_team_id=2), pins=pins)
        self.assertEqual(rec['kickoff_source_kind'], K.KIND_PINNED)
        self.assertEqual(rec['kickoff_source'], 'https://club.test/nota')
        self.assertEqual(rec['kickoff_slot_state'], K.SLOT_NOT_CHECKED_DECIDED)

    def test_load_slots_returns_the_shape_the_policy_reads(self):
        import json
        import tempfile
        with tempfile.NamedTemporaryFile('w', suffix='.json', delete=False, encoding='utf-8') as fh:
            json.dump({'slots': {'الدوري الإسباني': {'utc': ['17:30'], 'applies': ['2026-10-01', '2027-06-30'],
                                                     'days': 'weekend'}}}, fh, ensure_ascii=False)
            path = fh.name
        try:
            loaded = K.load_slots(path)
        finally:
            os.unlink(path)
        rec = run(row(date='2026-12-20', kickoff_utc='2026-12-20T17:30:00Z'), slots=loaded)
        self.assertEqual(rec['kickoff_slot_state'], K.SLOT_KEPT)

    def test_a_free_text_channels_source_never_lands_in_the_url_field(self):
        import build_match_center as B
        prev = [{'match_key': '2026-12-06|15:15|athletic-club|real-madrid', 'date': '2026-12-06',
                 'kickoff_utc': '2026-12-06T15:15:00Z', 'home_ar': 'أتلتيك بلباو', 'away_ar': 'ريال مدريد',
                 'competition_ar': 'الدوري الإسباني', 'status': 'not_started', 'state': 'single_source',
                 'scorers': {'home': [], 'away': []},
                 'legacy_keys': ['2026-12-06|15:15|ys:8315|ys:8633'],
                 'canon': '2026-12-06T15:15:00Z|ys:8315|ys:8633'}]
        ch = {'match_key': '2026-12-06|15:15|ys:8315|ys:8633', 'date': '2026-12-06',
              'kickoff_utc': '2026-12-06T15:15:00Z', 'home_name_ar': 'أتلتيك بلباو', 'away_name_ar': 'ريال مدريد',
              'competition': 'الدوري الإسباني', 'canon': '2026-12-06T15:15:00Z|ys:8315|ys:8633',
              'status': 'confirmed', 'match_state': 'not_started', 'kickoff_source': '365scores'}
        doc = {'schema': 4, 'block': 'match_center', 'note': 'n', 'commentators_checked_at': 'x',
               'updated_at': '2026-12-06T07:30:56Z', 'matches': prev}
        out, _ = B.build(doc, [ch], [], [], {}, '2026-12-06T12:00:00Z')
        rec = out['matches'][0]
        self.assertEqual(rec.get('kickoff_source_note'), '365scores')
        self.assertIsNone(rec.get('kickoff_source'))

    def test_the_unrecorded_count_is_reported_by_the_build(self):
        rows = [row(), row(match_key='2026-12-21|17:30|ys:1|ys:2', date='2026-12-21',
                           kickoff_utc='2026-12-21T17:30:00Z', source_url=None, read_at_utc=None)]
        counts = K.apply(rows, SLOTS, {}, NOW)
        self.assertEqual(counts['unrecorded'], 1)
