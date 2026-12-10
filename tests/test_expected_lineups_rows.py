"""The row sizes a screen draws, built here from the same `line` the player carries.

`rows` was never built. `export_lineups.py:84` copies `sd.get('rows')`, so the
published document carried 120 sides with an eleven and no `rows` on any of them, and every screen that draws bands
rebuilt the partition from `line` itself. One fact, one field: the builder that owns `line` owns the rows.

The reader itself says: `LineupsSection.kt:316-326` reads exactly one thing
inside each row object - `count`. So a row is `{"count": n}`, the whole row is that, and `row_index`, `position` and
`label_ar` are not written, because nothing reads them. Two of the reader's behaviours fail the whole list rather
than one row: a non-object element returns `emptyList()`, and a missing or zero `count` returns `emptyList()`. One
bad row does not degrade the screen, it empties it - so every element is asserted to be an object with a positive
integer `count`.

A side whose starters carry no `line` of the source's own gets `rows: null`, not a partition: the four overlay sides
are exactly that case. The note that says why stays out of the document and in the builder's run output.

The published-file tests below are the ones the owner asked for: they fail on today's file (120 of 120 sides with an
eleven carry no `rows`) and pass on the first build that carries it.
"""
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_expected_lineups as B  # noqa: E402

PUBLISHED = os.path.join(ROOT, 'expected_lineups.json')

# 4-2-3-1 read off the pitch: keeper, four, two, three, one
FOUR_TWO_THREE_ONE = [0, 1, 1, 1, 1, 2, 2, 3, 3, 3, 4]


def a_side(lines=None, source='365scores', formation='4-2-3-1'):
    lines = FOUR_TWO_THREE_ONE if lines is None else lines
    starters = [{'name_latin': 'p%d' % i, 'position': 'GK' if i == 0 else 'DF', 'x': 50, 'y': 10 * i,
                 'line': lines[i]} for i in range(len(lines))]
    return {'formation': formation, 'source': source, 'has_field_positions': True, 'starters': starters}


class TheBuilderBuildsTheRowSizes(unittest.TestCase):

    def test_a_four_line_formation_gives_five_rows_of_the_right_sizes(self):
        rows, why = B.rows_of(a_side())
        self.assertEqual(rows, [{'count': 1}, {'count': 4}, {'count': 2}, {'count': 3}, {'count': 1}])
        self.assertIsNone(why)

    def test_a_row_is_only_a_count(self):
        # the reader reads one key; anything else here is a field nothing reads
        rows, _ = B.rows_of(a_side())
        for row in rows:
            self.assertIsInstance(row, dict)
            self.assertEqual(list(row), ['count'])

    def test_every_count_is_a_positive_int(self):
        # the reader returns emptyList() for the whole array on a missing or zero count, so this is an array guard
        rows, _ = B.rows_of(a_side())
        for row in rows:
            self.assertIsInstance(row['count'], int)
            self.assertNotIsInstance(row['count'], bool)
            self.assertGreater(row['count'], 0)

    def test_the_rows_cover_the_eleven(self):
        rows, _ = B.rows_of(a_side())
        self.assertEqual(sum(r['count'] for r in rows), 11)
        self.assertEqual(len(rows), len({p['line'] for p in a_side()['starters']}))

    def test_the_rows_are_in_pitch_order(self):
        lines = [0, 1, 1, 2, 2, 2, 3, 3, 3, 3, 4]
        rows, _ = B.rows_of(a_side(lines))
        self.assertEqual([r['count'] for r in rows], [1, 2, 3, 4, 1])

    def test_the_players_keep_their_line(self):
        side = a_side()
        before = [p['line'] for p in side['starters']]
        B.attach_rows([{'home': side, 'away': None}])
        self.assertEqual([p['line'] for p in side['starters']], before)

    def test_attach_rows_writes_the_field_on_every_side_with_an_eleven(self):
        home, away = a_side(), a_side([0, 1, 1, 1, 2, 2, 2, 2, 3, 3, 3])
        with_rows, without = B.attach_rows([{'home': home, 'away': away}])
        self.assertEqual((with_rows, without), (2, 0))
        self.assertEqual([r['count'] for r in away['rows']], [1, 3, 4, 3])

    def test_no_side_level_label_is_written(self):
        # `rows_source`/`rows_note` are held by the owner until something is shown to read them
        side = a_side()
        B.attach_rows([{'home': side, 'away': None}])
        self.assertEqual(sorted(k for k in side if k.startswith('rows')), ['rows'])


class TheBuilderRefusesToInventRows(unittest.TestCase):

    def test_a_starter_with_no_line_is_not_a_row(self):
        # the four overlay sides: an eleven, a pitch we drew, and no line of the source's own
        self.assertEqual(B.rows_of(a_side([None] * 11)), (None, 'no_source_rows'))

    def test_one_missing_line_is_enough_to_refuse_the_side(self):
        lines = list(FOUR_TWO_THREE_ONE)
        lines[7] = None
        self.assertEqual(B.rows_of(a_side(lines)), (None, 'no_source_rows'))

    def test_a_side_without_an_eleven_gets_no_rows_and_no_reason(self):
        self.assertEqual(B.rows_of({'formation': '4-4-2', 'starters': []}), (None, None))
        self.assertEqual(B.rows_of({'formation': '4-4-2', 'starters': [{'line': 0}] * 10}), (None, None))

    def test_a_refused_side_still_carries_the_field(self):
        side = a_side([None] * 11)
        with_rows, without = B.attach_rows([{'home': side, 'away': None}])
        self.assertEqual((with_rows, without), (0, 1))
        self.assertIn('rows', side)
        self.assertIsNone(side['rows'])


class ThePublishedFileCarriesTheRowSizes(unittest.TestCase):
    """Red on today's file, green on the first build that carries `rows`."""

    @classmethod
    def setUpClass(cls):
        with open(PUBLISHED, encoding='utf-8') as fh:
            cls.doc = json.load(fh)
        cls.sides = [(f.get('match_key'), s, f.get(s)) for f in cls.doc.get('fixtures') or []
                     for s in ('home', 'away') if f.get(s)]
        cls.with_eleven = [x for x in cls.sides if len((x[2].get('starters') or [])) == 11]

    def test_the_file_has_sides_with_an_eleven(self):
        self.assertGreater(len(self.with_eleven), 0)

    def test_every_side_with_an_eleven_carries_the_field(self):
        missing = [k for k, s, side in self.with_eleven if 'rows' not in side]
        self.assertEqual(missing, [], '%d of %d sides with an eleven carry no `rows`'
                         % (len(missing), len(self.with_eleven)))

    def test_every_drawn_row_is_a_positive_count_and_covers_the_eleven(self):
        drawn = 0
        for key, sd, side in self.with_eleven:
            rows = side.get('rows')
            if not rows:
                continue
            drawn += 1
            with self.subTest(fixture=key, side=sd):
                self.assertIsInstance(rows, list)
                for row in rows:
                    self.assertIsInstance(row, dict)
                    self.assertEqual(list(row), ['count'])
                    self.assertIsInstance(row['count'], int)
                    self.assertGreater(row['count'], 0)
                self.assertEqual(sum(r['count'] for r in rows), 11)
                lines = [p.get('line') for p in side['starters']]
                self.assertEqual(len(rows), len({v for v in lines if isinstance(v, int)}))
        self.assertGreater(drawn, 0, 'no side in the published file carries drawn rows yet')

    def test_a_side_with_an_eleven_and_no_line_says_null(self):
        for key, sd, side in self.with_eleven:
            if any(isinstance(p.get('line'), int) for p in side['starters']):
                continue
            with self.subTest(fixture=key, side=sd):
                self.assertIn('rows', side)
                self.assertIsNone(side['rows'])

    def test_every_side_in_the_file_carries_one_shape(self):
        """The whole file, not a sample: one key set across every side that carries rows.

        2026-12-10: 2 of 174 sides were in an older shape while every other side was `{count: n}` - one writer
        landing a row the others do not write. The failure message carries the number of sides covered, so a reader
        knows how much of the file this test actually saw.
        """
        shapes = {}
        for f in self.doc.get('fixtures') or []:
            for sd in ('home', 'away'):
                rows = (f.get(sd) or {}).get('rows')
                if not rows:
                    continue
                for row in rows:
                    shapes.setdefault(tuple(row), set()).add('%s %s' % (f.get('match_key'), sd))
        covered = len({s for v in shapes.values() for s in v})
        self.assertEqual(list(shapes), [('count',)],
                         '%d side(s) carry rows in %d shape(s): %s' % (covered, len(shapes), list(shapes)))


if __name__ == '__main__':
    unittest.main()
