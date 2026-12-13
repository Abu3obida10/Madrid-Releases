#!/usr/bin/env python3
"""A read this lane made once is part of the fill it writes, so the next cycle cannot write it away."""
import importlib.util, os, sys, unittest
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import commentator_job as J

def backfill_row(key, name='محمد بركات'):
    return {'match_key': key, 'state': 'announced', 'commentator_ar': name,
            'page_url': 'https://www.ysscores.com/ar/match/1/x', 'read_at': '2026-12-13T18:45:00Z',
            'note_ar': None, 'display': None, 'note_state': 'announced'}

def centre(*keys):
    return {'matches': [{'match_key': k, 'kickoff_utc': '2026-12-13T20:00:00Z'} for k in keys]}

class TheBackfillSurvivesTheNextCycle(unittest.TestCase):
    def test_a_backfill_row_the_cycle_did_not_read_is_in_the_fill(self):
        doc = J.fill_doc(centre('a'), {}, set(), set(), '2026-12-13T18:50:00Z', 48, backfill={'past-1': backfill_row('past-1')})
        self.assertIn('past-1', [r['match_key'] for r in doc['rows']])

    def test_a_row_the_cycle_read_wins_over_the_backfill(self):
        bf = {'a': backfill_row('a', name='اسم قديم')}
        doc = J.fill_doc(centre('a'), {}, {'a'}, set(), '2026-12-13T18:50:00Z', 48, backfill=bf)
        self.assertEqual([r for r in doc['rows'] if r['match_key'] == 'a'][0]['commentator_ar'], None)

    def test_running_the_same_cycle_twice_writes_the_same_rows(self):
        bf = {'past-1': backfill_row('past-1'), 'past-2': backfill_row('past-2')}
        one = J.fill_doc(centre('a'), {}, {'a'}, set(), '2026-12-13T18:50:00Z', 48, backfill=bf)
        two = J.fill_doc(centre('a'), {}, {'a'}, set(), '2026-12-13T18:50:00Z', 48, backfill=bf)
        self.assertEqual([r['match_key'] for r in one['rows']], [r['match_key'] for r in two['rows']])

    def test_no_backfill_file_is_not_an_error(self):
        self.assertEqual(J.read_backfill(ROOT + '/nope'), {})


if __name__ == '__main__':
    unittest.main()
