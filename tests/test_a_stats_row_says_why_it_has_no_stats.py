"""A stats row says why it has no stats, and the two ways the app drops a row silently are counted.

Contract: docs/state-contract.md §S4. Measured 2026-12-11 on the served file: 41 rows with empty `stats`, 40 of
them with no record at all, while the file's own counters read `stats_empty: 86` and `stats_empty_unrecorded: 85`.
And the app's reader (Real-TV build-240 `Books.kt`) drops a stat row in two ways nobody could see: a `key` outside
its fourteen, and a `home`/`away` that does not parse as a number (`toDoubleOrNull() ?: continue`).
"""
import json
import os
import sys
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
SCRIPTS = os.path.join(ROOT, 'scripts')
sys.path.insert(0, SCRIPTS)
import published_state as P


def doc(rows):
    return {'matches': rows}


class TheRowSaysWhy(unittest.TestCase):
    def test_a_row_with_stats_is_present(self):
        shaped = P.shape_stats_row({'state': 'finished', 'stats': [{'key': 'possession', 'home': 1, 'away': 2}]})
        self.assertEqual(shaped['fields']['stats'], {'state': 'present'})

    def test_every_empty_row_gets_one_of_the_six(self):
        for state in ('not_started', 'no_fotmob_id', 'outside_read_window', 'fotmob_unreadable', 'not_read',
                      'not_played', 'left_centre_coverage', 'ys_only', 'finished'):
            shaped = P.shape_stats_row({'state': state})
            record = shaped['fields']['stats']
            self.assertIn(record['state'], P.ABSENCE, state)
            self.assertEqual(P.check_absence(record), [], state)

    def test_a_finished_row_with_no_reason_says_nobody_probed(self):
        # the row that used to be a silent empty `stats`
        shaped = P.shape_stats_row({'state': 'finished', 'match_key': 'k'})
        self.assertEqual(shaped['fields']['stats'], {'state': 'not_probed', 'reason': 'no_probe_issued'})

    def test_the_state_word_is_kept_beside_the_new_axes(self):
        shaped = P.shape_stats_row({'state': 'ys_only'})
        self.assertEqual(shaped['state'], 'ys_only')
        self.assertEqual(shaped['provenance_state'], 'single_source')


class TheAppDropsRowsSilently(unittest.TestCase):
    def test_a_key_the_app_has_no_slot_for_is_counted(self):
        d = doc([{'stats': [{'key': 'possession'}, {'key': 'xg'}, {'key': 'tackles'}]}])
        self.assertEqual(P.stats_key_ignored(d), 2)

    def test_a_non_numeric_value_is_counted(self):
        d = doc([{'stats': [{'key': 'possession', 'home': '47', 'away': '53%'},
                            {'key': 'shots', 'home': 'many', 'away': 3},
                            {'key': 'fouls', 'home': None, 'away': 3}]}])
        self.assertEqual(P.stat_value_not_numeric(d), 2)

    def test_a_percent_suffix_is_a_number(self):
        d = doc([{'stats': [{'key': 'possession', 'home': '47%', 'away': '53%'}]}])
        self.assertEqual(P.stat_value_not_numeric(d), 0)

    def test_the_counters_are_recomputable_from_the_file(self):
        # the builder publishes these two; the test proves the derivation agrees with the rows of the served file,
        # so a counter that drifts from its rows is caught even before a rebuild.
        served = os.path.join(ROOT, 'match_stats.json')
        with open(served, encoding='utf-8') as fh:
            d = json.load(fh)
        counts = dict(d.get('counts') or {})
        counts['stats_key_ignored'] = P.stats_key_ignored(d)
        counts['stat_value_not_numeric'] = P.stat_value_not_numeric(d)
        d['counts'] = counts
        self.assertEqual(P.check_counters(d, 'match_stats.json'), [])

    def test_a_counter_that_drifts_from_its_rows_is_caught(self):
        served = os.path.join(ROOT, 'match_stats.json')
        with open(served, encoding='utf-8') as fh:
            d = json.load(fh)
        d['counts'] = dict(d.get('counts') or {}, stats_key_ignored=99, stat_value_not_numeric=0)
        problems = P.check_counters(d, 'match_stats.json')
        self.assertTrue(any('stats_key_ignored' in p for p in problems), problems)


if __name__ == '__main__':
    unittest.main()
