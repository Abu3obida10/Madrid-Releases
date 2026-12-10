#!/usr/bin/env python3
"""A sentence about the source needs a measurement behind it, and the row says which one.

Owner 2026-12-09 19:35 (parent): `competition_has_no_xi_in_file` is a fact about OUR file - no other fixture of the
same competition in this same file carries an XI - and the row published it as a claim about the source. Owner
2026-12-10 01:40 (parent): the replacement went too far the other way. A `none` row whose own page had been read
carried «البطولة دي مااتفحصتش عند المصدر لسه», so a fixture that WAS read said nobody had read its competition, and
the reader was told to wait for somebody who was never coming.

The rule now: the row's own page read is the first evidence, and it names its time; a registry verdict speaks only
for a row with no page read, and only when the verdict is written explicitly. An entry that merely counts a listing
is a measurement of the listing, never a claim about coverage.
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
READ_SENTENCE = b.READ_NO_XI_AR % '09/12 11:58'
MEASURED = {'الدوري العراقي': {'competition_ar': 'الدوري العراقي', 'read_at': '2026-12-09T17:34:00Z',
                              'listing_matches': 0, 'matches_with_xi': 0}}
NOT_COVERED = {'الدوري العراقي': {'competition_ar': 'الدوري العراقي', 'read_at': '2026-12-09T17:34:00Z',
                                  'listing_matches': 0, 'verdict': 'source_does_not_cover'}}


def row(state, comp, ko, reason=None, read=True):
    r = {'state': state, 'competition_ar': comp, 'kickoff_utc': ko, 'reason_ar': reason}
    if read:
        r.update({'checked_at': READ_AT, 'read_mode': 'live'})
    return r


class Labels(unittest.TestCase):
    def run_rows(self, rows, measured=None):
        b.mark_waiting(rows, NOW, measured)
        return rows

    def test_a_listing_count_never_becomes_a_claim_about_coverage(self):
        rows = self.run_rows([row('none', 'الدوري العراقي', '2026-12-10T18:00:00Z', b.NO_XI_AR, read=False)],
                             MEASURED)
        self.assertEqual(rows[0]['reason_ar'], b.NO_XI_AR)

    def test_an_explicit_verdict_speaks_for_a_row_that_was_never_read(self):
        rows = self.run_rows([row('none', 'الدوري العراقي', '2026-12-10T18:00:00Z', b.NO_XI_AR, read=False)],
                             NOT_COVERED)
        self.assertEqual(rows[0]['reason_ar'], b.NOT_MAPPED_REASON_AR['source_does_not_cover'])
        self.assertEqual(rows[0]['waiting_why'], 'page_not_read')

    def test_a_read_row_keeps_its_own_evidence_whatever_the_registry_says(self):
        rows = self.run_rows([row('none', 'الدوري العراقي', '2026-12-10T18:00:00Z', b.NO_XI_AR)], NOT_COVERED)
        self.assertEqual(rows[0]['reason_ar'], READ_SENTENCE)

    def test_an_unread_row_says_what_our_file_holds_and_not_what_the_source_lacks(self):
        rows = self.run_rows([row('none', 'دوري الدرجة الثانية المصري', '2026-12-10T18:00:00Z', b.NO_XI_AR,
                                  read=False)], MEASURED)
        self.assertEqual(rows[0]['reason_ar'], b.NO_XI_AR)
        self.assertEqual(rows[0]['waiting_why'], 'page_not_read')

    def test_a_wait_keeps_the_sentence_its_own_read_produced(self):
        rows = self.run_rows([row('both', 'ليغا', '2026-12-09T10:00:00Z'),
                              row('none', 'ليغا', '2026-12-10T20:00:00Z', b.NO_XI_AR)], MEASURED)
        self.assertIs(rows[1]['waiting'], True)
        self.assertEqual(rows[1]['reason_ar'], READ_SENTENCE)

    def test_no_label_on_a_none_row_names_the_source_as_the_reason(self):
        """Every branch, both registries: the sentence describes our own check, and nothing else."""
        branches = [row('none', 'الدوري العراقي', '2026-12-10T18:00:00Z', b.NO_XI_AR),
                    row('none', 'بطولة متقاسة' + 'ش', '2026-12-10T18:00:00Z', b.NO_XI_AR, read=False),
                    row('none', 'ليغا', '2026-12-09T09:00:00Z', b.NO_XI_AR),
                    row('none', 'ليغا', None, b.NO_XI_AR),
                    row('none', None, '2026-12-10T18:00:00Z', b.NO_XI_AR),
                    row('both', 'ليغا', '2026-12-09T10:00:00Z'),
                    row('none', 'ليغا', '2026-12-10T21:00:00Z', b.NO_XI_AR)]
        allowed = (b.NO_XI_AR, b.WAITING_AR, READ_SENTENCE, b.NOT_MAPPED_REASON_AR['source_does_not_cover'])
        for measured in ({}, MEASURED, NOT_COVERED):
            rows = [dict(r) for r in branches]
            b.mark_waiting(rows, NOW, measured)
            for r in rows:
                if r['state'] != 'none':
                    continue
                self.assertNotIn('لا يحمل', r['reason_ar'])
                self.assertIn(r['reason_ar'], allowed)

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
        self.assertEqual(rows[0]['reason_ar'], b.NO_XI_AR)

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

    def test_the_fallback_sentence_names_our_work_and_not_the_source(self):
        """A reader takes «صفحة المصدر» as the source falling short, and it is our mapping that is not done."""
        self.assertNotIn('المصدر', b.NOT_MAPPED_REASON_AR_FALLBACK)
        self.assertEqual(b.not_mapped_reason_ar(None), b.NOT_MAPPED_REASON_AR_FALLBACK)
        self.assertEqual(b.not_mapped_reason_ar('unclassified'), b.NOT_MAPPED_REASON_AR_FALLBACK)

    def test_the_file_label_names_the_file_and_nothing_else(self):
        self.assertNotIn('المصدر', b.NO_XI_AR)
        self.assertIn('الملف', b.NO_XI_AR)

    def test_the_read_sentence_names_the_page_and_the_time(self):
        self.assertIn('اتقرأت', b.READ_NO_XI_AR)
        self.assertIn('%s', b.READ_NO_XI_AR)
        self.assertNotIn('لسه', b.READ_NO_XI_AR)

    def test_every_sentence_that_names_the_source_is_one_this_file_can_evidence(self):
        """The inventory, pinned by name: a new sentence about the source means touching this list on purpose.

        `READ_ZERO_AR` names the page and blames our parse; `WAITING_AR` is the fallback when a read time cannot be
        parsed; `source_does_not_cover` is chosen by `unmapped_coverage.classify`, which records the listing it
        measured. `READ_NO_XI_AR` and `NO_XI_AR` do not name the source at all - they name the page we read and the
        file we wrote - which is why they are absent from this set and present in the test below.
        """
        named = {b.READ_ZERO_AR, b.WAITING_AR, b.NOT_MAPPED_REASON_AR['source_does_not_cover'],
                 b.NOT_MAPPED_REASON_AR['name_variant_in_listing'],
                 b.NOT_MAPPED_REASON_AR['names_disagree_at_kickoff'],
                 b.NOT_MAPPED_REASON_AR['no_game_near_kickoff']}
        everything = set(b.NOT_MAPPED_REASON_AR.values())
        everything |= {getattr(b, n) for n in dir(b) if n.endswith('_AR') and isinstance(getattr(b, n), str)}
        everything.add(b.NOT_MAPPED_REASON_AR_FALLBACK)
        self.assertEqual({x for x in everything if 'المصدر' in x}, named)
        self.assertNotIn('المصدر', b.READ_NO_XI_AR)
        self.assertNotIn('المصدر', b.NO_XI_AR)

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
