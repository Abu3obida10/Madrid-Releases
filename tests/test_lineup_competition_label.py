#!/usr/bin/env python3
"""A `none` row's sentence says what was measured, and never what nobody measured.

Owner 2026-12-09 19:35 (parent): `competition_has_no_xi_in_file` is a fact about OUR file - no other fixture of the
same competition in this same file carries an XI - and the row published it as «المصدر لا يحمل تشكيلة متوقعة لهذه
المباراة», a claim about the source. Two labels replace it: the file's own answer for a competition whose listing was
read and counted, and "not checked" for every other one. A registry row with no read time or no count is not a
measurement, and the writer must not treat it as one.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_expected_lineups as b  # noqa: E402

NOW = b.dt.datetime(2026, 12, 9, 12, 0, tzinfo=b.dt.timezone.utc)
MEASURED = {'الدوري العراقي': {'competition_ar': 'الدوري العراقي', 'read_at': '2026-12-09T17:34:00Z',
                              'listing_matches': 0, 'matches_with_xi': 0}}


def row(state, comp, ko, reason=None):
    return {'state': state, 'competition_ar': comp, 'kickoff_utc': ko, 'reason_ar': reason}


class Labels(unittest.TestCase):
    def run_rows(self, rows, measured=None):
        b.mark_waiting(rows, NOW, measured)
        return rows

    def test_a_measured_competition_gets_the_files_own_answer(self):
        rows = self.run_rows([row('none', 'الدوري العراقي', '2026-12-10T18:00:00Z', b.NO_XI_AR)], MEASURED)
        self.assertEqual(rows[0]['reason_ar'], b.NO_XI_AR)
        self.assertEqual(rows[0]['waiting_why'], 'competition_has_no_xi_in_file')

    def test_an_unmeasured_competition_says_it_was_not_checked(self):
        rows = self.run_rows([row('none', 'دوري الدرجة الثانية المصري', '2026-12-10T18:00:00Z', b.NO_XI_AR)], MEASURED)
        self.assertEqual(rows[0]['reason_ar'], b.NOT_MEASURED_AR)

    def test_a_wait_keeps_the_waiting_sentence_whatever_the_registry_says(self):
        rows = self.run_rows([row('both', 'ليغا', '2026-12-09T18:00:00Z'),
                              row('none', 'ليغا', '2026-12-09T20:00:00Z', b.NO_XI_AR)], MEASURED)
        self.assertEqual(rows[1]['reason_ar'], b.WAITING_AR)

    def test_no_label_on_a_none_row_names_the_source_as_the_reason(self):
        """Every branch, both registries: the sentence describes our file or our own check, nothing else."""
        branches = [row('none', 'الدوري العراقي', '2026-12-10T18:00:00Z', b.NO_XI_AR),
                    row('none', 'بطولة متقاسة' + 'ش', '2026-12-10T18:00:00Z', b.NO_XI_AR),
                    row('none', 'ليغا', '2026-12-09T09:00:00Z', b.NO_XI_AR),
                    row('none', 'ليغا', None, b.NO_XI_AR),
                    row('none', None, '2026-12-10T18:00:00Z', b.NO_XI_AR),
                    row('both', 'ليغا', '2026-12-09T18:00:00Z'),
                    row('none', 'ليغا', '2026-12-09T21:00:00Z', b.NO_XI_AR)]
        for measured in ({}, MEASURED):
            rows = [dict(r) for r in branches]
            b.mark_waiting(rows, NOW, measured)
            for r in rows:
                if r['state'] != 'none':
                    continue
                self.assertNotIn('لا يحمل', r['reason_ar'])
                self.assertIn(r['reason_ar'], (b.NO_XI_AR, b.NOT_MEASURED_AR, b.WAITING_AR))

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
        rows = self.run_rows([row('none', 'الدوري العراقي', '2026-12-10T18:00:00Z', b.NO_XI_AR)], got)
        self.assertEqual(rows[0]['reason_ar'], b.NOT_MEASURED_AR)

    def test_an_entry_without_a_count_is_not_a_measurement(self):
        for n in (None, '0', True, 0.0):
            got = self.load([{'competition_ar': 'الدوري العراقي', 'read_at': '2026-12-09T17:34:00Z',
                              'listing_matches': n}])
            self.assertEqual(got, {}, n)
            rows = self.run_rows([row('none', 'الدوري العراقي', '2026-12-10T18:00:00Z', b.NO_XI_AR)], got)
            self.assertEqual(rows[0]['reason_ar'], b.NOT_MEASURED_AR, n)

    def test_a_counted_zero_is_a_measurement(self):
        """Zero games in the listing is the measurement itself, so 0 must pass the gate that rejects None and '0'."""
        got = self.load([{'competition_ar': 'الدوري العراقي', 'read_at': '2026-12-09T17:34:00Z',
                          'listing_matches': 0, 'evidence': 'both days read, 0 games of this competition'}])
        self.assertIn('الدوري العراقي', got)
        rows = self.run_rows([row('none', 'الدوري العراقي', '2026-12-10T18:00:00Z', b.NO_XI_AR)], got)
        self.assertEqual(rows[0]['reason_ar'], b.NO_XI_AR)

    def test_the_fallback_sentence_names_our_work_and_not_the_source(self):
        """A reader takes «صفحة المصدر» as the source falling short, and it is our mapping that is not done."""
        self.assertNotIn('المصدر', b.NOT_MAPPED_REASON_AR_FALLBACK)
        self.assertEqual(b.not_mapped_reason_ar(None), b.NOT_MAPPED_REASON_AR_FALLBACK)
        self.assertEqual(b.not_mapped_reason_ar('unclassified'), b.NOT_MAPPED_REASON_AR_FALLBACK)

    def test_the_file_label_names_the_file_and_nothing_else(self):
        self.assertNotIn('المصدر', b.NO_XI_AR)
        self.assertIn('الملف', b.NO_XI_AR)

    def test_every_sentence_that_names_the_source_is_one_this_file_can_evidence(self):
        """The inventory, pinned by name: a new sentence about the source means touching this list on purpose.

        `NOT_MEASURED_AR` and `WAITING_AR` are our own state; `READ_ZERO_AR` names the page and blames our parse;
        the four map entries are chosen by `unmapped_coverage.classify`, which records the listing it measured in
        `coverage_evidence`. Anything else that starts naming the source fails here.
        """
        named = {b.NOT_MEASURED_AR, b.READ_ZERO_AR, b.WAITING_AR,
                 b.NOT_MAPPED_REASON_AR['source_does_not_cover'],
                 b.NOT_MAPPED_REASON_AR['name_variant_in_listing'],
                 b.NOT_MAPPED_REASON_AR['names_disagree_at_kickoff'],
                 b.NOT_MAPPED_REASON_AR['no_game_near_kickoff']}
        everything = set(b.NOT_MAPPED_REASON_AR.values())
        everything |= {getattr(b, n) for n in dir(b) if n.endswith('_AR') and isinstance(getattr(b, n), str)}
        everything.add(b.NOT_MAPPED_REASON_AR_FALLBACK)
        self.assertEqual({x for x in everything if 'المصدر' in x}, named)

    def test_the_registry_on_disk_records_a_read_time_and_a_count_on_every_row(self):
        with open(b.COVERAGE_PATH, encoding='utf-8') as fh:
            doc = json.load(fh)
        self.assertEqual(doc.get('schema'), 'lineup-competition-coverage/1')
        for e in doc.get('measured') or []:
            self.assertTrue(e.get('competition_ar'))
            self.assertTrue(e.get('read_at'), e)
            self.assertIsInstance(e.get('listing_matches'), int, e)
            self.assertTrue(e.get('evidence'), e)

    def test_the_loader_reads_the_registry_on_disk(self):
        got = b.measured_competitions()
        self.assertIn('الدوري العراقي', got)
        self.assertEqual(got['الدوري العراقي']['listing_matches'], 0)


if __name__ == '__main__':
    unittest.main()
