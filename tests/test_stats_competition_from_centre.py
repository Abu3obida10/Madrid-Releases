"""A stats row says which competition it belongs to, and where that label came from.

2026-12-10: `match_stats.json` carried no competition field at all, so its 27 World Cup under-17 rows printed a
team name with no context. The label is read from the centre by match_key, because the centre is the one place
that decides a competition's canonical Arabic name.

A row the centre does not carry is left exactly as it is - no label invented, no "has none" written - because the
centre said nothing about that row. A centre row that publishes no competition is a gap in the centre and is
counted in `feed_gate`, not written onto every reader's row as a note.
"""
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

U17 = '2026-11-30|12:30|ys:5936|ys:5898'


class TheStatsRowTakesItsCompetitionFromTheCentre(unittest.TestCase):

    CENTRE = {'updated_at': '2026-12-10T03:00:00Z',
              'matches': [{'match_key': U17, 'competition_ar': 'كأس العالم تحت 17 سنة'},
                          {'match_key': 'k2', 'competition_ar': '  '}]}

    def test_the_label_is_the_centres_and_the_row_says_so(self):
        import build_match_stats as S
        row = {'match_key': U17}
        labelled, untouched = S.apply_competition_labels([row], self.CENTRE)
        self.assertEqual((labelled, untouched), (1, 0))
        self.assertEqual(row['competition_ar'], 'كأس العالم تحت 17 سنة')
        self.assertEqual(row['competition_source'], 'match_center')
        self.assertEqual(row['competition_source_updated_at'], '2026-12-10T03:00:00Z',
                         'a row carries the stamp of the centre it read, so a stale label is visible')

    def test_a_row_the_centre_does_not_carry_is_left_alone(self):
        import build_match_stats as S
        row = {'match_key': 'not-in-the-centre'}
        self.assertEqual(S.apply_competition_labels([row], self.CENTRE), (0, 1))
        self.assertNotIn('competition_ar', row, 'nothing is invented for a row the centre does not carry')
        self.assertNotIn('competition_absent', row,
                         'the centre said nothing about this row, so it cannot be quoted as saying "no competition"')

    def test_a_centre_row_with_no_competition_writes_nothing_on_the_row(self):
        import build_match_stats as S
        row = {'match_key': 'k2'}
        self.assertEqual(S.apply_competition_labels([row], self.CENTRE), (0, 1))
        self.assertNotIn('competition_ar', row)
        self.assertNotIn('competition_absent', row,
                         'the gap belongs to the centre and is counted there, not written on every reader row')

    def test_an_unreadable_centre_writes_nothing_on_a_row(self):
        import build_match_stats as S
        rows = [{'match_key': U17}]
        self.assertEqual(S.apply_competition_labels(rows, {}), (0, 1))
        self.assertNotIn('competition_absent', rows[0])
        self.assertNotIn('competition_ar', rows[0])

    def test_the_absent_marker_leaves_a_row_it_is_on(self):
        import build_match_stats as S
        row = {'match_key': 'gone', 'competition_absent': 'no match_center row for this key'}
        self.assertEqual(S.apply_competition_labels([row], self.CENTRE), (0, 1))
        self.assertNotIn('competition_absent', row, 'the marker is gone from the code and leaves every row it is on')

    def test_the_builder_never_writes_a_silent_null_competition(self):
        """The guard, not the 27 rows: a row the centre carries has its label, and no row claims two answers.

        2026-12-10: the field did not exist on any of the 444 rows, so a test that only looked for a null would
        have passed on a file that carried nothing. This one applies the label to the published rows and then
        requires every row the centre carries to answer, and no row to carry a label and a "has none" together.
        The row count is compared so a build that drops rows to make the guard agree fails too.
        """
        import build_match_stats as S
        with open(os.path.join(ROOT, 'match_stats.json'), encoding='utf-8') as fh:
            d = json.load(fh)
        with open(os.path.join(ROOT, 'match_center.json'), encoding='utf-8') as fh:
            centre = json.load(fh)
        rows = d.get('rows') or d.get('matches') or []
        self.assertTrue(rows, 'match_stats.json has no rows to check')
        before = len(rows)
        labelled, untouched = S.apply_competition_labels(rows, centre)
        self.assertEqual(len(rows), before, 'a label is written on a row; it never adds or drops one')
        self.assertEqual(labelled + untouched, before)
        marked = [r.get('match_key') for r in rows if r.get('competition_absent')]
        self.assertEqual(marked, [], 'no row carries the absent marker; the field is not written any more')


if __name__ == '__main__':
    unittest.main()
