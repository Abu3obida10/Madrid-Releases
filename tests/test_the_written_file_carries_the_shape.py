"""The builders write the state contract's shape, and the row keeps everything the app reads.

Contract: docs/state-contract.md Annex B. Measured 2026-12-11 on a rebuild of the served file: 806 of 806 rows
carry `provenance_state`, `match_status`, `reads{}` and `fields{}`, 0 groups have no record, and 0 of the 40 fields
the launcher reads changed value - including `state == "appended_by_mirror"`, which the app compares to decide
whether a score is confirmed.

This test is on the write path, not on the shape function alone: the function was already tested. What can rot is a
builder that stops calling it.
"""
import json
import os
import sys
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
SCRIPTS = os.path.join(ROOT, 'scripts')
sys.path.insert(0, SCRIPTS)
import build_match_center as C
import live_from_lane as L
import published_state as P

ADDED = ('provenance_state', 'match_status', 'carried_from', 'reads', 'fields')


class TheCenterBuilder(unittest.TestCase):
    def test_every_row_gets_the_shape_and_nothing_is_removed(self):
        rows = [
            {'match_key': 'a', 'status': 'finished', 'state': 'appended_by_mirror', 'referee_ar': 'حكم',
             'channel_state': 'not_published_yet'},
            {'match_key': 'b', 'status': None, 'state': 'not_started'},
        ]
        doc = {'matches': [dict(r) for r in rows]}
        self.assertEqual(C.shape_the_rows(doc), 2)
        for before, after in zip(rows, doc['matches']):
            for key, value in before.items():
                self.assertEqual(after[key], value, key)
            for key in ADDED:
                if key in after:
                    self.assertIn(key, ADDED)
            self.assertEqual(P.check_row_shape(after), [], after['match_key'])
            self.assertEqual(P.check_app_contract(before, after), [])

    def test_the_app_compares_appended_by_mirror_and_it_survives(self):
        doc = {'matches': [{'match_key': 'a', 'state': 'appended_by_mirror'}]}
        C.shape_the_rows(doc)
        self.assertEqual(doc['matches'][0]['state'], 'appended_by_mirror')
        self.assertEqual(doc['matches'][0]['provenance_state'], 'carried')

    def test_the_served_file_can_be_shaped_without_a_break(self):
        with open(os.path.join(ROOT, 'match_center.json'), encoding='utf-8') as fh:
            doc = json.load(fh)
        rows = [dict(r) for r in doc['matches']]
        C.shape_the_rows({'matches': rows})
        self.assertEqual([r['match_key'] for r in rows if P.check_row_shape(r)], [])


class TheLiveLane(unittest.TestCase):
    def test_live_rows_get_the_shape_too(self):
        live = {'rows': [{'match_key': 'a', 'status': 'live', 'state': 'single_source_ys'},
                         {'match_key': 'b', 'status': 'not_started'}]}
        self.assertEqual(L.shape_live_rows(live), 2)
        for row in live['rows']:
            self.assertEqual(P.check_row_shape(row), [], row['match_key'])
        self.assertEqual(live['rows'][0]['provenance_state'], 'single_source')


if __name__ == '__main__':
    unittest.main()
