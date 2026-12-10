"""A stats row says which competition it belongs to, including the rows this run did not rebuild.

2026-12-10: the label pass ran on this run's rows, and the merge with the file on disk ran after it. A row
the run did not touch came back from the disk after the last label pass and shipped with neither a label
nor the note that it has none: measured on the 04:46Z file, 74 of 444 rows (38 owed a label, 36 owed
a label). The pass now runs again on the rows that ship.
"""
import inspect
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

U17 = '2026-11-30|12:30|ys:5936|ys:5898'
SENIOR = '2026-12-01|20:00|ys:100|ys:200'
GONE = '2026-12-02|20:00|ys:300|ys:400'


class TheLabelReachesTheRowsThatShip(unittest.TestCase):

    CENTRE = {'updated_at': '2026-12-10T03:00:00Z',
              'matches': [{'match_key': U17, 'competition_ar': 'كأس العالم تحت 17 سنة'},
                          {'match_key': SENIOR, 'competition_ar': 'الدوري الإسباني'}]}

    def test_a_row_the_run_did_not_rebuild_is_labelled_after_the_merge(self):
        import build_match_stats as S
        import lineup_index_merge as M
        disk = [{'match_key': U17, 'stats': {'shots': 4}}]
        built = [{'match_key': SENIOR, 'stats': {'shots': 7}}]
        labelled, untouched = S.apply_competition_labels(built, self.CENTRE)
        self.assertEqual((labelled, untouched), (1, 0))
        merged = M.merge_rows(disk, [], built)
        self.assertNotIn('competition_ar', [r for r in merged if r['match_key'] == U17][0])
        labelled, untouched = S.apply_competition_labels(merged, self.CENTRE)
        self.assertEqual((labelled, untouched), (2, 0))
        for row in merged:
            self.assertIn('competition_ar', row)
            self.assertNotIn('competition_absent', row)

    def test_the_pass_runs_after_the_merge_in_the_builder(self):
        import build_match_stats as S
        source = inspect.getsource(S.main)
        merge_at = source.index('lineup_index_merge.merge_rows')
        later = source.index('apply_competition_labels', merge_at)
        self.assertGreater(later, merge_at)

    def test_a_row_the_centre_drops_keeps_its_label_and_is_not_marked_absent(self):
        import build_match_stats as S
        row = {'match_key': GONE, 'competition_ar': 'الدوري الإسباني',
               'competition_source': 'match_center', 'competition_source_updated_at': 'old'}
        labelled, untouched = S.apply_competition_labels([row], self.CENTRE)
        self.assertEqual((labelled, untouched), (0, 1))
        self.assertEqual(row['competition_ar'], 'الدوري الإسباني',
                         'the label was true when the centre carried the row; the row is orphaned, not wrong')
        self.assertNotIn('competition_absent', row)

    def test_a_label_from_another_source_is_kept_and_not_marked_absent(self):
        import build_match_stats as S
        row = {'match_key': GONE, 'competition_ar': 'كأس مصر', 'competition_source': 'match_scorers'}
        labelled, untouched = S.apply_competition_labels([row], self.CENTRE)
        self.assertEqual((labelled, untouched), (0, 1))
        self.assertEqual(row['competition_ar'], 'كأس مصر')
        self.assertNotIn('competition_absent', row)


if __name__ == '__main__':
    unittest.main()
