"""A stats row says which competition it belongs to, and where that label came from.

2026-12-10: `match_stats.json` carried no competition field at all, so its 27 World Cup under-17 rows printed a
team name with no context. The label is read from the centre by match_key, because the centre is the one place
that decides a competition's canonical Arabic name; a row the centre does not carry says so instead of a null.
"""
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
        labelled, absent = S.apply_competition_labels([row], self.CENTRE)
        self.assertEqual(labelled, 1)
        self.assertEqual(absent, 0)
        self.assertEqual(row['competition_ar'], 'كأس العالم تحت 17 سنة')
        self.assertEqual(row['competition_source'], 'match_center')
        self.assertEqual(row['competition_source_updated_at'], '2026-12-10T03:00:00Z',
                         'a row carries the stamp of the centre it read, so a stale label is visible')

    def test_a_row_the_centre_does_not_carry_says_so_instead_of_a_silent_null(self):
        import build_match_stats as S
        row = {'match_key': 'not-in-the-centre'}
        labelled, absent = S.apply_competition_labels([row], self.CENTRE)
        self.assertEqual((labelled, absent), (0, 1))
        self.assertEqual(row['competition_absent'], 'no match_center row for this key')
        self.assertNotIn('competition_ar', row, 'nothing is invented for a row the centre does not carry')

    def test_a_blank_competition_in_the_centre_counts_as_absent(self):
        import build_match_stats as S
        row = {'match_key': 'k2'}
        self.assertEqual(S.apply_competition_labels([row], self.CENTRE), (0, 1))
        self.assertNotIn('competition_ar', row)

    def test_an_unreadable_centre_leaves_every_row_marked_absent(self):
        import build_match_stats as S
        rows = [{'match_key': U17}]
        self.assertEqual(S.apply_competition_labels(rows, {}), (0, 1))
        self.assertEqual(rows[0]['competition_absent'], 'no match_center row for this key')

    def test_the_builder_never_writes_a_silent_null_competition(self):
        """The guard, not the 27 rows: every row either has a label with its source, or says it is absent.

        2026-12-10: the field did not exist on any of the 444 rows, so a test that only looked for a null would
        have passed on a file that carried nothing. This one applies the label to the published rows and then
        requires every row to answer - a row with neither a label nor `competition_absent` fails here, and the
        row count is compared so a build that drops rows to make the guard agree fails too.
        """
        import json
        import build_match_stats as S
        d = json.load(open(os.path.join(ROOT, 'match_stats.json'), encoding='utf-8'))
        centre = json.load(open(os.path.join(ROOT, 'match_center.json'), encoding='utf-8'))
        rows = d.get('rows') or d.get('matches') or []
        self.assertTrue(rows, 'match_stats.json has no rows to check')
        before = len(rows)
        S.apply_competition_labels(rows, centre)
        self.assertEqual(len(rows), before, 'a label is written on a row; it never adds or drops one')
        silent = [r.get('match_key') for r in rows
                  if not (r.get('competition_ar') or '').strip() and not r.get('competition_absent')]
        self.assertEqual(silent, [], 'a row without a competition label must say competition_absent, not nothing')


if __name__ == '__main__':
    unittest.main()
