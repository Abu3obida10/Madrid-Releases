#!/usr/bin/env python3
"""Every kickoff says where its time came from, and the four answers are counted in the file.

Owner 2026-12-09 (parent, 12:27): every kickoff must record its origin - a page this row names, a record it already
carried, the competition's schedule, or unknown - and what is unknown stays unknown. `kickoff_source_kind` existed
but had no word for a time lifted from a record the row already carried, so the adoption path published `pinned`, a
word that reads as "a page settled this"; and a row publishing no kickoff carried null, which a reader counting
cells cannot tell from "a time nobody can source". These tests hold the vocabulary to every origin the tree can
produce, hold unknown to unknown, and hold the tally published beside the file to the rows it counts.
"""
import datetime as dt
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'scripts'))

import kickoff_policy as K  # noqa: E402

NOW = dt.datetime(2026, 12, 9, 12, 0, tzinfo=dt.timezone.utc)


def row(**over):
    rec = {'match_key': '2026-12-20|17:30|ys:1|ys:2', 'date': '2026-12-20',
           'competition_ar': 'الدوري الإسباني', 'kickoff_utc': '2026-12-20T17:30:00Z',
           'status': 'not_started', 'home_team_id': 1, 'away_team_id': 2}
    rec.update(over)
    return rec


class TheVocabularyCoversEveryOrigin(unittest.TestCase):
    def test_a_time_taken_from_a_key_the_row_carried_is_not_pinned(self):
        # The adoption path - a reading the table refuses, and a key the row already carried naming an hour the
        # competition plays - left record_source() through agreement='corrected' and published `pinned`. No page
        # stated that minute: the hour came from the key.
        rec = row(kickoff_policy='corrected_from_rejected_key', kickoff_source_agreement='corrected',
                  kickoff_evidence={'source': 'rejected_legacy_key', 'key': '2026-12-20|20:00|ys:1|ys:2'})
        self.assertEqual(K.record_source(rec), K.KIND_CARRIED_FROM_KEY)
        self.assertEqual(rec['kickoff_source_kind'], K.KIND_CARRIED_FROM_KEY)

    def test_a_row_with_no_published_time_says_no_time_not_null(self):
        rec = row(kickoff_utc=None, kickoff_state='not_announced', kickoff_policy='impossible_slot')
        self.assertEqual(K.record_source(rec), K.KIND_NO_TIME)
        self.assertEqual(rec['kickoff_source_kind'], K.KIND_NO_TIME)

    def test_a_time_with_no_record_behind_it_stays_unknown(self):
        rec = row()
        self.assertEqual(K.record_source(rec), K.KIND_UNRECORDED)

    def test_a_correction_that_recovers_the_canon_hour_is_not_pinned(self):
        # A pin whose own note says no page states the minute - the hour was the canon the row already carried and
        # the slot table only judged it - publishes canon_fallback, and the time does not move.
        pins = {'corrections': [{'home_team_id': 1, 'away_team_id': 2, 'date': '2026-12-20',
                                 'kickoff_utc': '2026-12-20T17:30:00Z', 'recovered_from': 'canon',
                                 'note_ar': 'الوقت من الكانون',
                                 'evidence': {'source_url': 'https://example.test/listing',
                                              'read_at_utc': '2026-12-09T05:06:09Z',
                                              'read_by': 'the listing said 19:30 and it was refused'}}]}
        rec = row(canon='2026-12-20T17:30:00Z|ys:1|ys:2')
        K.apply([rec], {}, pins, NOW)
        self.assertEqual(rec['kickoff_utc'], '2026-12-20T17:30:00Z')
        self.assertEqual(rec['kickoff_source_kind'], K.KIND_CANON_FALLBACK)

    def test_a_correction_a_page_settled_stays_pinned(self):
        pins = {'corrections': [{'home_team_id': 1, 'away_team_id': 2, 'date': '2026-12-20',
                                 'kickoff_utc': '2026-12-20T17:30:00Z', 'note_ar': 'النادي أعلن',
                                 'evidence': {'source_url': 'https://club.test/nota',
                                              'read_at_utc': '2026-12-08T04:02:00Z',
                                              'quote': 'a las 18:30'}}]}
        rec = row(canon='2026-12-20T17:30:00Z|ys:1|ys:2')
        K.apply([rec], {}, pins, NOW)
        self.assertEqual(rec['kickoff_source_kind'], K.KIND_PINNED)


class TheTallyCoversTheFile(unittest.TestCase):
    def test_every_row_lands_in_one_bucket(self):
        rows = [row(source_url='https://example.test/m', read_at_utc='2026-12-07T22:00:00Z'),
                row(kickoff_policy='corrected_from_rejected_key', kickoff_source_agreement='corrected',
                    kickoff_evidence={'key': '2026-12-20|20:00|ys:1|ys:2'}),
                row(),
                row(kickoff_utc=None, kickoff_state='not_announced')]
        for r in rows:
            K.record_source(r)
        o = K.origin_counts(rows)
        self.assertEqual(o['rows'], 4)
        self.assertEqual(o['read'] + o['from_previous_record'] + o['from_competition_schedule']
                         + o['unknown'] + o['no_time'], 4)
        self.assertEqual(o['unrecognised'], 0)
        self.assertEqual(o['read'], 1)
        self.assertEqual(o['from_previous_record'], 1)
        self.assertEqual(o['unknown'], 1)
        self.assertEqual(o['no_time'], 1)
        self.assertEqual(o['from_competition_schedule'], 0)

    def test_a_key_that_names_an_hour_while_the_row_names_none_is_counted(self):
        rec = row(kickoff_utc=None)
        K.record_source(rec)
        o = K.origin_counts([rec])
        self.assertEqual(o['key_time_no_row_time'], 1)
        self.assertEqual(o['no_time'], 1)

    def test_the_tally_is_a_tally_and_not_a_target(self):
        # unknown is the number that has to fall by reading pages, never by relabelling a row.
        rec = row()
        K.record_source(rec)
        self.assertEqual(K.origin_counts([rec])['unknown'], 1)
        self.assertEqual(K.origin_counts([rec])['read'], 0)


class TheRuleIsCheckedOnTheRow(unittest.TestCase):
    def test_carried_from_key_must_name_the_key(self):
        rec = row(kickoff_policy='corrected_from_rejected_key', kickoff_source_agreement='corrected')
        K.record_source(rec)
        why = [c['why'] for c in K.source_kind_conflicts([rec])]
        self.assertTrue(any('carried_from_key' in w for w in why), why)

    def test_no_time_on_a_row_that_publishes_a_time_is_a_conflict(self):
        rec = row(kickoff_source_kind=K.KIND_NO_TIME)
        why = [c['why'] for c in K.source_kind_conflicts([rec])]
        self.assertTrue(any('no_time' in w for w in why), why)

    def test_a_time_whose_evidence_names_the_table_is_a_conflict(self):
        rec = row(kickoff_source_kind=K.KIND_OWN_READ, kickoff_source='https://example.test/m',
                  kickoff_evidence={'source': 'slot_table'})
        why = [c['why'] for c in K.source_kind_conflicts([rec])]
        self.assertTrue(any('schedule' in w for w in why), why)
        self.assertEqual(K.origin_counts([rec])['from_competition_schedule'], 1)


if __name__ == '__main__':
    unittest.main()
