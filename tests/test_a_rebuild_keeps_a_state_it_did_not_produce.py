#!/usr/bin/env python3
"""A cycle that reads nothing new does not erase the state an earlier read established.

2026-12-19 (parent 03:19, measured 04:37): nine rows whose page carries no commentator field were corrected to
`source_page_has_no_field`, and the next `refresh-commentators` cycle wrote `commentator_state: null` over them -
the builder only ever wrote `state` from the read it had just made. Measured on origin/main's
pipeline/commentator_fill.json at 02:31Z: commentator_state None on 9 rows, the word gone within two hours.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import commentator_job as J


class ARebuildKeepsAStateItDidNotProduce(unittest.TestCase):
    def _doc(self, prev_rows, centre_matches, keys):
        centre = {'updated_at': '2026-12-19T02:00:00Z', 'matches': centre_matches}
        return J.fill_doc(centre, {'rows': []}, keys, set(), '2026-12-19T02:00:00Z', 30,
                          prev={'rows': prev_rows})

    def test_the_word_survives_a_cycle_that_found_no_name(self):
        prev = [{'match_key': 'k', 'commentator_state': 'source_page_has_no_field',
                 'reason': 'page_without_commentator_block', 'state': 'source_page_has_no_field'}]
        centre = [{'match_key': 'k', 'competition_ar': 'د', 'home_ar': 'أ', 'away_ar': 'ب',
                   'kickoff_utc': '2026-12-19T14:00:00Z', 'commentators': []}]
        doc = self._doc(prev, centre, ['k'])
        row = [r for r in doc['rows'] if r['match_key'] == 'k'][0]
        self.assertEqual(row['commentator_state'], 'source_page_has_no_field')
        self.assertEqual(row['reason'], 'page_without_commentator_block')

    def test_a_name_still_wins(self):
        prev = [{'match_key': 'k', 'commentator_state': 'source_page_has_no_field'}]
        centre = [{'match_key': 'k', 'competition_ar': 'د', 'home_ar': 'أ', 'away_ar': 'ب',
                   'kickoff_utc': '2026-12-19T14:00:00Z', 'commentator_ar': 'عصام الشوالي',
                   'commentators': []}]
        doc = self._doc(prev, centre, ['k'])
        row = [r for r in doc['rows'] if r['match_key'] == 'k'][0]
        self.assertEqual(row['state'], 'announced')
        self.assertFalse(row.get('commentator_state') == 'source_page_has_no_field',
                         'a read that names a commentator may not keep a word that says the page has no field')


if __name__ == '__main__':
    unittest.main()
