#!/usr/bin/env python3
"""A row with no lineup says one sentence to the screen, and everything else about it stays a field.

2026-12-11: the screen is not the place for our plumbing. «المصدر مش شايل المسابقة في قايمة اليوم» told the reader
which source we asked, and «اتشيك 54 مرة · آخر قراءة 11/12 الساعة 00:48» told him our counter and our clock. He wants
one thing from a match row: is the sheet there. So every row with no lineup draws «التشكيلة لسه ما نزلتش» and
nothing else - no source, no count, no read time, no competition name - while `waiting`, `waiting_why`,
`checks_without_xi`, `checked_at`, `coverage` and `coverage_evidence` stay on the row for the lanes that decide what
to read next. That is how this lane tells a competition the source does not cover from a read that was too early;
it is not how the screen talks.

What stays from the older contracts: the registry gate. An entry without a read time or without an integer count is
not a measurement, and it still separates the two reasons a row has no page - as a field, not as a sentence.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_expected_lineups as b  # noqa: E402

NOW = b.dt.datetime(2026, 12, 9, 12, 0, tzinfo=b.dt.timezone.utc)
READ_AT = '2026-12-09T09:58:00+00:00'                   # 11:58 Cairo on 2026-12-09
READ_SENTENCE = b.NO_LINEUP_AR
MEASURED = {'الدوري العراقي': {'competition_ar': 'الدوري العراقي', 'read_at': '2026-12-09T17:34:00Z',
                              'listing_matches': 0, 'matches_with_xi': 0}}
NOT_COVERED = {'الدوري العراقي': {'competition_ar': 'الدوري العراقي', 'read_at': '2026-12-09T17:34:00Z',
                                  'listing_matches': 0, 'verdict': 'listing_does_not_carry_this_competition'}}
SENTENCES = (b.NO_LINEUP_AR,)
TECHNICAL = ('read_mode', 'mapping', '.json', 'xi_state', 'checked_at', 'null', 'None', 'state:')


def row(state, comp, ko, reason=None, read=True):
    r = {'state': state, 'competition_ar': comp, 'kickoff_utc': ko, 'reason_ar': reason}
    if read:
        r.update({'checked_at': READ_AT, 'read_mode': 'live'})
    return r


class Labels(unittest.TestCase):
    def run_rows(self, rows, measured=None):
        b.mark_waiting(rows, NOW, measured)
        return rows

    def test_a_row_that_was_never_read_says_we_could_not_reach_a_page(self):
        rows = self.run_rows([row('none', 'الدوري العراقي', '2026-12-10T18:00:00Z', b.NO_XI_AR, read=False)],
                             MEASURED)
        self.assertEqual(rows[0]['reason_ar'], b.NO_PAGE_AR)
        self.assertEqual(rows[0]['waiting_why'], 'page_not_read')

    def test_a_registry_verdict_never_becomes_the_sentence(self):
        """The five Iraqi rows were labelled "the competition has not been checked at the source" while carrying
        their own live read time. A verdict about a competition cannot be drawn on a match row."""
        rows = self.run_rows([row('none', 'الدوري العراقي', '2026-12-10T18:00:00Z', b.NO_XI_AR, read=False)],
                             NOT_COVERED)
        self.assertEqual(rows[0]['reason_ar'], b.NO_PAGE_AR)
        self.assertEqual(rows[0]['waiting_why'], 'competition_not_in_listing')

    def test_a_read_row_whose_competition_the_listing_does_not_carry_says_so_and_stops_waiting(self):
        """2026-12-11: this row was read, its competition is absent from the source's day listing, and it published
        «اتشيك …» with `waiting: true` - a promise that a build would look again at a page the listing does not
        carry. The registry's verdict measures the listing, so the row names the listing and carries the verdict."""
        rows = self.run_rows([row('none', 'الدوري العراقي', '2026-12-10T18:00:00Z', b.NO_XI_AR)], NOT_COVERED)
        self.assertIs(rows[0]['waiting'], False)
        self.assertEqual(rows[0]['waiting_why'], 'source_does_not_cover')
        self.assertEqual(rows[0]['coverage'], 'source_does_not_cover')
        self.assertEqual(rows[0]['reason_ar'], b.NO_LINEUP_AR)

    def test_a_read_row_in_a_competition_nothing_measured_keeps_its_own_evidence(self):
        rows = self.run_rows([row('none', 'ليغا', '2026-12-10T18:00:00Z', b.NO_XI_AR)], NOT_COVERED)
        self.assertEqual(rows[0]['reason_ar'], READ_SENTENCE)
        self.assertNotIn('coverage', rows[0])

    def test_a_wait_keeps_the_sentence_its_own_read_produced(self):
        rows = self.run_rows([row('both', 'ليغا', '2026-12-09T10:00:00Z'),
                              row('none', 'ليغا', '2026-12-10T20:00:00Z', b.NO_XI_AR)], MEASURED)
        self.assertIs(rows[1]['waiting'], True)
        self.assertEqual(rows[1]['reason_ar'], READ_SENTENCE)

    def test_every_branch_draws_the_one_sentence(self):
        branches = [row('none', 'الدوري العراقي', '2026-12-10T18:00:00Z', b.NO_XI_AR),
                    row('none', 'بطولة متقاسة' + 'ش', '2026-12-10T18:00:00Z', b.NO_XI_AR, read=False),
                    row('none', 'ليغا', '2026-12-09T09:00:00Z', b.NO_XI_AR),
                    row('none', 'ليغا', None, b.NO_XI_AR),
                    row('none', None, '2026-12-10T18:00:00Z', b.NO_XI_AR),
                    row('both', 'ليغا', '2026-12-09T10:00:00Z'),
                    row('none', 'ليغا', '2026-12-10T21:00:00Z', b.NO_XI_AR)]
        for measured in ({}, MEASURED, NOT_COVERED):
            rows = [dict(r) for r in branches]
            b.mark_waiting(rows, NOW, measured)
            for r in rows:
                if r['state'] != 'none':
                    continue
                self.assertEqual(r['reason_ar'], b.NO_LINEUP_AR)

    def test_no_sentence_names_the_source_or_a_competition(self):
        for s in SENTENCES:
            self.assertNotIn('المصدر', s)
            self.assertNotIn('البطولة', s)
            self.assertNotIn('لسه', s.replace(b.NO_XI_AR, ''))

    def test_no_sentence_carries_a_technical_token(self):
        for s in SENTENCES + (b.READ_ZERO_AR,):
            for token in TECHNICAL:
                self.assertNotIn(token, s, (token, s))

    def test_a_fixture_with_no_page_gets_one_sentence_whatever_the_class(self):
        for reason in (None, 'unclassified', 'name_variant_in_listing',
                       'names_disagree_at_kickoff', 'kickoff_disagrees_with_listing', 'no_game_near_kickoff',
                       'two_candidates', 'competition_differs'):
            self.assertEqual(b.not_mapped_reason_ar(reason), b.NOT_MAPPED_AR, reason)

    def test_a_competition_the_source_does_not_carry_draws_the_same_sentence_as_every_other_absence(self):
        """The class still separates the worlds in the data - `unmapped[].reason` and `coverage` carry it - and it
        no longer picks a sentence: the screen is not told which of them this row is."""
        self.assertEqual(b.not_mapped_reason_ar('source_does_not_cover'), b.NOT_MAPPED_AR)
        self.assertEqual(b.not_mapped_reason_ar('name_variant_in_listing'), b.NOT_MAPPED_AR)
        for token in TECHNICAL:
            self.assertNotIn(token, b.NO_LINEUP_AR)

    def test_the_one_sentence_has_no_time_no_count_and_no_zone(self):
        self.assertNotIn('%s', b.NO_LINEUP_AR)
        self.assertNotIn('القاهرة', b.NO_LINEUP_AR)
        self.assertNotIn('المصدر', b.NO_LINEUP_AR)
        self.assertFalse(any(ch.isdigit() for ch in b.NO_LINEUP_AR), b.NO_LINEUP_AR)

    def load(self, entries):
        """The registry as the writer reads it, through the one gate that decides what counts as a measurement."""
        import tempfile
        fh = tempfile.NamedTemporaryFile('w', suffix='.json', delete=False, encoding='utf-8')
        json.dump({'schema': 'lineup-competition-coverage/1', 'measured': entries}, fh, ensure_ascii=False)
        fh.close()
        self.addCleanup(os.unlink, fh.name)
        return b.measured_competitions(fh.name)

    def test_an_entry_without_a_read_time_is_not_a_measurement(self):
        got = self.load([{'competition_ar': 'الدوري العراقي', 'listing_matches': 0}])
        self.assertEqual(got, {})
        rows = self.run_rows([row('none', 'الدوري العراقي', '2026-12-10T18:00:00Z', b.NO_XI_AR, read=False)], got)
        self.assertEqual(rows[0]['reason_ar'], b.NO_LINEUP_AR)

    def test_an_entry_without_a_count_is_not_a_measurement(self):
        for n in (None, '0', True, 0.0):
            got = self.load([{'competition_ar': 'الدوري العراقي', 'read_at': '2026-12-09T17:34:00Z',
                              'listing_matches': n}])
            self.assertEqual(got, {}, n)

    def test_a_counted_zero_is_a_measurement(self):
        """Zero games in the listing is the measurement itself, so 0 must pass the gate that rejects None and '0'."""
        got = self.load([{'competition_ar': 'الدوري العراقي', 'read_at': '2026-12-09T17:34:00Z',
                          'listing_matches': 0, 'evidence': 'both days read, 0 games of this competition'}])
        self.assertIn('الدوري العراقي', got)

    def test_the_registry_on_disk_records_a_read_time_and_a_count_on_every_row(self):
        with open(b.COVERAGE_PATH, encoding='utf-8') as fh:
            doc = json.load(fh)
        self.assertEqual(doc.get('schema'), 'lineup-competition-coverage/1')
        for e in doc.get('measured') or []:
            self.assertTrue(e.get('competition_ar'))
            self.assertTrue(e.get('read_at'), e)
            self.assertIsInstance(e.get('listing_matches'), int, e)
            self.assertTrue(e.get('evidence'), e)
            # a file that measures something has to say what it measured, and what that measurement concludes
            self.assertEqual(e.get('measured_from'), 'today_listing', e)
            self.assertTrue(e.get('verdict'), e)
            self.assertNotEqual(e.get('verdict'), 'source_does_not_cover', e)

    def test_the_loader_reads_the_registry_on_disk(self):
        got = b.measured_competitions()
        self.assertIn('الدوري العراقي', got)
        self.assertEqual(got['الدوري العراقي']['listing_matches'], 0)


if __name__ == '__main__':
    unittest.main()
