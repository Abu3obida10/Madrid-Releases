"""The contract guard measures every published file, and only fails a file that claimed to be migrated.

Contract: docs/state-contract.md §9 and §11. Measured 2026-12-11: the repo had no single place that said how many
published files still carry a bare `state`, an absence word outside the six, or an empty field with no reason. The
numbers lived in whoever last ran a query. This guard is that place, and S2 runs it in report mode so the baseline
is a measurement rather than an opinion.
"""
import os
import shutil
import sys
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
SCRIPTS = os.path.join(ROOT, 'scripts')
sys.path.insert(0, SCRIPTS)
import state_contract_guard as G


DOC = {
    'generated_at': '2026-12-11T00:00:00Z',
    'matches': [
        {'key': 'a', 'state': 'not_started', 'status': 'finished', 'stats': None, 'stats_absent': {'state': 'absent'}},
        {'key': 'b', 'referee': None, 'evidence': 'channels_frequencies.json: satellite line for beIN 1 on 7W'},
        {'key': 'c', 'state': 'single_source_365scores'},
    ],
}


class Measuring(unittest.TestCase):
    def setUp(self):
        self.counts = G.measure('x.json', DOC)

    def test_a_bare_state_and_status_are_named(self):
        self.assertEqual(self.counts['bare_state_or_status'], ['state', 'status'])

    def test_an_absence_word_outside_the_dictionary_is_counted(self):
        self.assertIn('not_started', self.counts['legacy_absence_words'])

    def test_an_empty_field_with_a_record_beside_it_is_not_counted(self):
        # row a: stats is empty and stats_absent says why, so only row b's referee is unrecorded
        self.assertEqual(self.counts['empty_fields_without_reason'], 1)

    def test_provenance_held_as_prose_is_counted(self):
        self.assertEqual(self.counts['prose_provenance_fields'], 1)

    def test_an_unregistered_counter_is_named(self):
        doc = dict(DOC, rows_with_a_score=3)
        self.assertEqual(G.measure('x.json', doc)['unregistered_counters'], ['rows_with_a_score'])


class Judging(unittest.TestCase):
    def test_the_breaks_are_named_by_clause(self):
        breaks = G.judge('x.json', G.measure('x.json', DOC))
        self.assertTrue(any('§4.1' in b for b in breaks), breaks)
        self.assertTrue(any('§6.2' in b for b in breaks), breaks)

    def test_a_file_with_no_state_field_is_clean(self):
        counts = G.measure('x.json', {'items': [{'title': 'a'}]})
        self.assertEqual(G.judge('x.json', counts), [])


class Running(unittest.TestCase):
    def test_the_report_is_green_with_no_migrated_file(self):
        # report mode: an unmigrated tree exits 0, because the number is the point and every file is unmigrated
        self.assertEqual(G.main(['--json']), 0)

    def test_enforce_passes_while_no_file_claims_to_be_migrated(self):
        self.assertEqual(G.main(['--enforce']), 0)


if __name__ == '__main__':
    unittest.main()


class TheChannelsArray(unittest.TestCase):
    """`channels[]` is the only path a frequency takes to a screen (Real-TV build-240 parseBroadcasters)."""

    DOC = {'matches': [
        {'match_key': 'a', 'channel_ar': 'beIN 1', 'channels': [
            {'channel_ar': 'beIN 1', 'satellites': [
                {'satellite': 'Badr-8', 'position': '26.0E', 'frequency_mhz': 11804},
                {'satellite': 'Es-hail-2', 'position': '25.5E', 'frequency_mhz': 10810}]}]},
        {'match_key': 'b', 'channel_ar': 'SSC 1'},
        {'match_key': 'c'},
    ]}

    def test_the_array_and_its_satellites_are_counted(self):
        counts = G.measure('x.json', self.DOC)
        self.assertEqual(counts['rows_with_channels_array'], 1)
        self.assertEqual(counts['satellites_in_arrays'], 2)
        self.assertEqual(counts['satellites_with_a_frequency'], 2)

    def test_a_flat_name_with_no_array_is_counted_and_not_refused(self):
        counts = G.measure('x.json', self.DOC)
        self.assertEqual(counts['channel_without_array'], 1)
        self.assertFalse(any('§B7' in b for b in G.judge('x.json', counts)), G.judge('x.json', counts))

    def test_a_file_that_lost_the_array_against_the_last_audit_is_refused(self):
        import json as _json
        import tempfile
        old_root = G.ROOT
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, 'health'))
            with open(os.path.join(tmp, 'match_center.json'), 'w', encoding='utf-8') as fh:
                _json.dump({'matches': [{'match_key': 'a'}]}, fh)
            with open(os.path.join(tmp, 'health', 'state_contract.json'), 'w', encoding='utf-8') as fh:
                _json.dump({'files': {'match_center.json': {'rows_with_channels_array': 361}}}, fh)
            G.ROOT = tmp
            try:
                self.assertEqual(G.main(['--enforce']), 0, 'an unmarked file is not enforced')
                import io
                from contextlib import redirect_stdout
                buf = io.StringIO()
                with redirect_stdout(buf):
                    G.main(['--json'])
                report = _json.loads(buf.getvalue())
                breaks = report['files']['match_center.json']['breaks']
                self.assertTrue(any('§B7' in b for b in breaks), breaks)
            finally:
                G.ROOT = old_root


class TheVerdict(unittest.TestCase):
    """§12.3: every number carries its denominator, and `CLEAN` is never printed over files outside the contract."""

    def setUp(self):
        import tempfile
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.old_root = G.ROOT
        G.ROOT = self.tmp

    def tearDown(self):
        import shutil
        G.ROOT = self.old_root
        shutil.rmtree(self.tmp)

    def write(self, name, doc):
        import json
        with open(os.path.join(self.tmp, name), 'w', encoding='utf-8') as fh:
            json.dump(doc, fh)

    def run_guard(self, *args):
        import contextlib
        import io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = G.main(list(args))
        return code, buf.getvalue()

    def test_a_file_with_no_marker_is_not_migrated_and_never_clean(self):
        self.write('a.json', DOC)
        code, out = self.run_guard('--file', 'a.json')
        self.assertIn('judged 1 · judged_under_contract 0 · not_applicable 1', out)
        self.assertIn('RESULT: NOT_MIGRATED', out)
        self.assertNotIn('RESULT: CLEAN', out)
        self.assertEqual(code, 0)

    def test_the_guard_says_out_loud_that_it_is_judging_nothing(self):
        self.write('a.json', DOC)
        _code, out = self.run_guard('--file', 'a.json')
        self.assertIn('judging nothing yet', out)

    def test_a_marked_file_that_breaks_fails_without_enforce(self):
        self.write('a.json', dict(DOC, state_contract='state-contract/1'))
        code, out = self.run_guard('--file', 'a.json')
        self.assertIn('judged_under_contract 1', out)
        self.assertIn('under the contract: accepted 0 · refused 1', out)
        self.assertIn('RESULT: BREAKS', out)
        self.assertIn('::error::a.json claims state_contract', out)
        self.assertEqual(code, 1)

    def test_a_file_that_breaks_nothing_is_clean(self):
        self.write('a.json', {'items': [{'title': 'a'}]})
        code, out = self.run_guard('--file', 'a.json')
        self.assertIn('RESULT: CLEAN', out)
        self.assertEqual(code, 0)

    def test_enforce_does_not_hold_an_unmarked_file_to_the_contract(self):
        # the marker is the claim (§9): --enforce says how many files are still outside, and refuses none of them.
        self.write('a.json', DOC)
        code, out = self.run_guard('--file', 'a.json', '--enforce')
        self.assertIn('1 file(s) with no `state_contract` marker break a clause and are not enforced', out)
        self.assertEqual(code, 0)
