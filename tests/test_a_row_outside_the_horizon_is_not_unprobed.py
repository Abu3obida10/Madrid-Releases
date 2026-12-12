"""A fixture the lane has not reached yet is not a fixture nobody asked about.

2026-12-12 (parent): the served `match_center.json` at 16:09:55Z carried `commentator_state: beyond_source_horizon`
on 298 of its 437 `not_started` rows. The lane reads a fixture's commentator page when the fixture comes inside a
7-day horizon (measured: the furthest lead that ever carried a name was 7.1 days; 2 of 326 fixtures beyond 7 days
carried one; 0 of 244 beyond 14 days did), so before that horizon the honest word is "outside the window this lane
reads", not "nobody tried".

`published_state.GROUP_STATE_MARKERS` did not know the word. An unclassified state word falls through to
`not_probed` / `no_probe_issued`, which says nobody tried - so the coverage table read 312 unprobed commentator
rows when the fixtures nobody had asked about were 14. The dictionary gains the word here, and the test refuses to
let an unclassified `commentator_state` read as a gap of ours again.
"""
import json
import os
import sys
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import published_state as P

CENTER = os.path.join(ROOT, 'match_center.json')


class TheHorizonIsAWindowAndNotAGap(unittest.TestCase):
    def test_a_row_beyond_the_horizon_is_outside_the_window(self):
        rec = P.shape_row({'match_key': 'x', 'commentator_state': 'beyond_source_horizon'})
        self.assertEqual(rec['fields']['commentator'],
                         {'state': 'outside_window', 'reason': 'before_read_window'})

    def test_a_row_with_a_name_is_still_present(self):
        rec = P.shape_row({'match_key': 'x', 'commentator_ar': 'خليل البلوشي',
                           'commentator_state': 'announced'})
        self.assertEqual(rec['fields']['commentator'], {'state': 'present'})

    def test_a_row_nobody_asked_about_still_reads_not_probed(self):
        # the word has to keep meaning something, or the fix would only move the silence.
        rec = P.shape_row({'match_key': 'x'})
        self.assertEqual(rec['fields']['commentator'],
                         {'state': 'not_probed', 'reason': 'no_probe_issued'})

    def test_the_served_file_has_no_unclassified_commentator_state(self):
        with open(CENTER, encoding='utf-8') as fh:
            rows = json.load(fh)['matches']
        walked = 0
        unclassified, unprobed, outside = [], 0, 0
        for row in rows:
            walked += 1
            shaped = P.shape_row(row)
            rec = shaped['fields']['commentator']
            if rec.get('reason') == 'unregistered_legacy_word':
                unclassified.append((row.get('match_key'), rec.get('state')))
            if rec.get('state') == 'not_probed':
                unprobed += 1
            if rec.get('state') == 'outside_window':
                outside += 1
        print('walked %d rows: outside_window %d, not_probed %d, unclassified %d'
              % (walked, outside, unprobed, len(unclassified)))
        self.assertEqual(walked, len(rows))
        self.assertEqual(unclassified, [])
        # a fixture past its horizon that reads "nobody tried" is the defect this file was written for.
        self.assertLess(unprobed, outside)


if __name__ == '__main__':
    unittest.main()
