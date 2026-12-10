"""A carried event row says which competition it belongs to.

2026-12-10: `match_events.json` shipped 282 rows and 191 of them had no `competition` key at all - not a
null, the key was missing. All 191 carried `carried: True`: the builder writes the field on the rows it
builds, and a carried row keeps its bytes, so a row written before that line existed never got one. 163 of
the 191 have a centre row by `match_key`; the other 28 say they have none.
"""
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

K1 = '2026-12-08|20:00|ys:1|ys:2'
K2 = '2026-12-08|22:00|ys:3|ys:4'
K3 = '2026-12-08|23:00|ys:5|ys:6'


class TheCarriedRowGetsItsCompetition(unittest.TestCase):

    CENTRE = [{'match_key': K1, 'competition_ar': 'الدوري الإسباني'},
              {'match_key': K2, 'competition_ar': '  '}]

    def test_a_carried_row_with_no_field_takes_the_centres_label(self):
        import build_match_events as E
        row = {'match_key': K1, 'carried': True}
        out = E.label_competition([row], self.CENTRE)
        self.assertEqual(out['labelled'], 1)
        self.assertEqual(row['competition'], 'الدوري الإسباني')
        self.assertNotIn('competition_absent', row)

    def test_a_row_the_centre_does_not_carry_is_left_alone(self):
        import build_match_events as E
        row = {'match_key': K3, 'carried': True}
        out = E.label_competition([row], self.CENTRE)
        self.assertEqual((out['labelled'], out['untouched']), (0, 1))
        self.assertNotIn('competition_absent', row,
                         'the centre said nothing about this row, so it cannot be quoted as saying "no competition"')
        self.assertNotIn('competition', row)

    def test_a_row_that_already_has_a_label_is_not_marked_absent(self):
        import build_match_events as E
        row = {'match_key': K3, 'competition': 'كأس مصر'}
        out = E.label_competition([row], self.CENTRE)
        self.assertEqual((out['labelled'], out['untouched']), (0, 1))
        self.assertEqual(row['competition'], 'كأس مصر')
        self.assertNotIn('competition_absent', row)

    def test_every_published_row_answers_after_the_pass(self):
        path = os.path.join(ROOT, 'match_events.json')
        if not os.path.isfile(path):
            self.skipTest('no published match_events.json to check')
        with open(path, encoding='utf-8') as fh:
            doc = json.load(fh)
        with open(os.path.join(ROOT, 'match_center.json'), encoding='utf-8') as fh:
            centre = json.load(fh).get('matches') or []
        rows = doc.get('matches') or []
        self.assertTrue(rows)
        before = len(rows)
        E = __import__('build_match_events')
        out = E.label_competition(rows, centre)
        self.assertEqual(len(rows), before)
        self.assertEqual(out['labelled'] + out['untouched'], len(rows))
        orphans = [r for r in rows if not (r.get('competition') or '').strip()
                   and not r.get('competition_absent')]
        marked = [r.get('match_key') for r in rows if r.get('competition_absent')]
        self.assertEqual(marked, [], 'no row carries the absent marker; the field is not written any more')


if __name__ == '__main__':
    unittest.main()
