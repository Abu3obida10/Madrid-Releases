"""A reshaped row keeps every (field, value) the launcher reads, including the ones it branches on.

Contract: docs/state-contract.md Annex B and B5. Measured 2026-12-11 on the served file and on Real-TV build-240:
`LiveMatch.kt:232` decides `scoreUnconfirmed` from `feedState == "appended_by_mirror"`. So renaming that state to
`carried` would have flipped 31 centre rows and 42 live rows from "unconfirmed" to "confirmed" without a single
field disappearing, and a test that only counted fields would have passed. The contract is (field, value).

The other half of the same measurement: `score_is_current` is absent on all 806 rows, so the second branch of that
same getter is dead. This test refuses to let the reshape invent it: a value that was not there stays not there.
"""
import json
import os
import sys
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
SCRIPTS = os.path.join(ROOT, 'scripts')
sys.path.insert(0, SCRIPTS)
import published_state as P

CENTER = os.path.join(ROOT, 'match_center.json')


def rows():
    with open(CENTER, encoding='utf-8') as fh:
        return json.load(fh)['matches']


class TheShapeIsAdditive(unittest.TestCase):
    def test_the_app_fields_survive_with_their_values(self):
        for row in rows()[:50]:
            self.assertEqual(P.check_app_contract(row, P.shape_row(row)), [], row.get('match_key'))

    def test_the_whole_file_passes_the_shape_and_the_app_contract(self):
        # the S3 report-mode number: 0 rows break the shape, 0 rows change what the app reads
        shape, app = [], []
        for row in rows():
            new = P.shape_row(row)
            if P.check_row_shape(new):
                shape.append((row.get('match_key'), P.check_row_shape(new)))
            if P.check_app_contract(row, new):
                app.append((row.get('match_key'), P.check_app_contract(row, new)))
        self.assertEqual(shape, [])
        self.assertEqual(app, [])

    def test_state_stays_because_the_app_compares_it(self):
        row = next(r for r in rows() if r.get('state') == 'appended_by_mirror')
        new = P.shape_row(row)
        self.assertEqual(new['state'], 'appended_by_mirror')
        self.assertEqual(new['provenance_state'], 'carried')

    def test_the_reader_leaves_the_state(self):
        row = next(r for r in rows() if r.get('state') == 'single_source_365scores')
        new = P.shape_row(row)
        self.assertEqual(new['provenance_state'], 'single_source')
        self.assertNotIn('365scores', new['provenance_state'])

    def test_a_lifecycle_word_is_not_a_provenance_word(self):
        row = next(r for r in rows() if r.get('state') == 'not_started')
        new = P.shape_row(row)
        self.assertEqual(new['provenance_state'], 'none')
        self.assertEqual(new['match_status'], 'scheduled')


class WhatTheShapeMayNotInvent(unittest.TestCase):
    def test_score_is_current_is_not_invented(self):
        # absent on every row of the served file, and the app reads it. The reshape copies, it does not fill.
        for row in rows()[:100]:
            self.assertNotIn('score_is_current', row)
            self.assertNotIn('score_is_current', P.shape_row(row))

    def test_a_value_that_is_there_is_carried_through(self):
        row = dict(next(r for r in rows() if r.get('state') == 'two_source_agree'))
        row['score_is_current'] = True
        self.assertTrue(P.shape_row(row)['score_is_current'])

    def test_a_group_with_nothing_and_no_marker_is_not_probed(self):
        new = P.shape_row({'match_key': 'x'})
        self.assertEqual(new['fields']['referee'], {'state': 'not_probed', 'reason': 'no_probe_issued'})
        self.assertEqual(P.check_row_shape(new), [])

    def test_a_marker_the_dictionary_cannot_read_fails_the_shape(self):
        new = P.shape_row({'match_key': 'x', 'referee_ar_absent': 'a word from 2025'})
        self.assertTrue(P.check_row_shape(new), 'an unclassifiable marker passed as if it were classified')

    def test_every_group_carries_a_record(self):
        new = P.shape_row({'match_key': 'x'})
        self.assertEqual(set(new['fields']), set(P.GROUPS))


if __name__ == '__main__':
    unittest.main()
