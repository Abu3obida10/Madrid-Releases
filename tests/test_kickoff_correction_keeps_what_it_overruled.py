#!/usr/bin/env python3
"""A correction that overrules a read says so on the row, and the disagreement is counted.

A time settled by a correction is published as the correction, and it should be: the pin carries the page and the
quote. What the row may not do is keep that settlement to itself. `kickoff_utc` was overwritten with no record of
the minute it replaced, and nothing compared the published value with the reads the row already carried - so a page
that came back stating the old minute changed nothing and was reported by no counter, leaving a fixed-looking time
whose only witness is the pin file. These tests hold the row to keeping the value it overruled, to flagging the read
that disagrees with it, and to counting that row in `two_reads_disagree` without moving what is published.
"""
import datetime as dt
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'scripts'))

import kickoff_policy as K  # noqa: E402

NOW = dt.datetime(2026, 12, 10, 4, 0, tzinfo=dt.timezone.utc)


def row(**over):
    rec = {'match_key': '2026-12-20|13:30|ys:1|ys:2', 'date': '2026-12-20',
           'competition_ar': 'كأس', 'kickoff_utc': '2026-12-20T13:30:00Z',
           'status': 'not_started', 'home_team_id': 1, 'away_team_id': 2}
    rec.update(over)
    return rec


def pins(ko):
    return {'corrections': [{'home_team_id': 1, 'away_team_id': 2, 'date': '2026-12-20',
                             'kickoff_utc': ko, 'note_ar': 'الصح 13:00',
                             'evidence': {'source_url': 'https://example.com/m',
                                          'read_at_utc': '2026-12-10T02:15:00Z',
                                          'quote': 'kick off 13:00'}}]}


class ACorrectionKeepsWhatItOverruled(unittest.TestCase):
    def test_a_moved_time_keeps_the_minute_it_replaced(self):
        rows = [row()]
        K.apply(rows, slots={}, pins=pins('2026-12-20T13:00:00Z'), now=NOW)
        rec = rows[0]
        self.assertEqual(rec['kickoff_utc'], '2026-12-20T13:00:00Z')
        self.assertEqual(rec['kickoff_previous_utc'], '2026-12-20T13:30:00Z')
        self.assertEqual(rec['kickoff_changed_at'], '2026-12-10T04:00:00Z')

    def test_a_correction_stating_the_same_minute_records_no_move(self):
        rows = [row()]
        K.apply(rows, slots={}, pins=pins('2026-12-20T13:30:00Z'), now=NOW)
        rec = rows[0]
        self.assertEqual(rec['kickoff_utc'], '2026-12-20T13:30:00Z')
        self.assertNotIn('kickoff_previous_utc', rec)
        self.assertNotIn('kickoff_changed_at', rec)


class AReadThatDisagreesIsFlaggedNotSilenced(unittest.TestCase):
    def test_a_read_stating_another_minute_is_flagged_and_counted(self):
        rows = [row(kickoff_sources=[{'value_utc': '2026-12-20T13:30:00Z', 'url': 'https://a.example/1',
                                      'read_at_utc': '2026-12-10T02:40:00Z', 'kind': K.KIND_OWN_READ}])]
        K.apply(rows, slots={}, pins=pins('2026-12-20T13:00:00Z'), now=NOW)
        rec = rows[0]
        # what is published is the correction, and the row still says where that came from
        self.assertEqual(rec['kickoff_utc'], '2026-12-20T13:00:00Z')
        self.assertEqual(K.record_source(rec), K.KIND_PINNED)
        self.assertEqual(rec['kickoff_source_disagreement']['value_utc'], '2026-12-20T13:30:00Z')
        self.assertEqual(rec['kickoff_source_disagreement']['source'], 'https://a.example/1')
        counts = K.origin_counts(rows)
        self.assertEqual(counts['two_reads_disagree'], 1)
        self.assertEqual(counts['correction_overruled_a_read'], 1)
        self.assertEqual(counts['by_kind'][K.KIND_CONFLICTED], 0)
        self.assertEqual(K.source_kind_conflicts(rows), [])

    def test_a_read_stating_the_same_minute_is_not_flagged(self):
        rows = [row(kickoff_sources=[{'value_utc': '2026-12-20T13:00:00Z', 'url': 'https://a.example/1',
                                      'read_at_utc': '2026-12-10T02:40:00Z', 'kind': K.KIND_OWN_READ}])]
        K.apply(rows, slots={}, pins=pins('2026-12-20T13:00:00Z'), now=NOW)
        self.assertNotIn('kickoff_source_disagreement', rows[0])
        self.assertEqual(K.origin_counts(rows)['two_reads_disagree'], 0)

    def test_a_row_no_correction_settled_is_still_counted_once(self):
        rows = [row(kickoff_sources=[{'value_utc': '2026-12-20T13:30:00Z', 'url': 'https://a.example/1',
                                      'read_at_utc': '2026-12-10T02:40:00Z', 'kind': K.KIND_OWN_READ},
                                     {'value_utc': '2026-12-20T14:00:00Z', 'url': 'https://b.example/2',
                                      'read_at_utc': '2026-12-10T02:41:00Z', 'kind': K.KIND_LISTING_READ,
                                      'source_display_zone': 'Asia/Riyadh'}])]
        K.apply(rows, slots={}, pins={}, now=NOW)
        self.assertEqual(K.record_source(rows[0]), K.KIND_CONFLICTED)
        self.assertNotIn('kickoff_source_disagreement', rows[0])
        self.assertEqual(K.origin_counts(rows)['two_reads_disagree'], 1)

    def test_a_flag_with_no_disagreeing_read_is_a_conflict(self):
        rec = row(kickoff_source_agreement='corrected',
                  kickoff_source='https://example.com/m',
                  kickoff_sources=[{'value_utc': '2026-12-20T13:30:00Z', 'url': 'https://a.example/1',
                                    'read_at_utc': '2026-12-10T02:40:00Z', 'kind': K.KIND_OWN_READ}],
                  kickoff_source_disagreement={'value_utc': '2026-12-20T13:30:00Z'})
        K.record_source(rec)
        why = [x['why'] for x in K.source_kind_conflicts([rec])]
        self.assertIn('a disagreement flag with no read stating another minute', why)


if __name__ == '__main__':
    unittest.main()
