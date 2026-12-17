"""The line a player stands on, read from the eleven's own y.

Owner 2026-12-09 14:30 Cairo (parent). The app's rows screen draws from `position_ar`, four buckets, so a side
published with a four-line formation (47 of 112 sides in the 12:23 file) cannot render as rows and the screen
counts the rows it drew instead. Measured before this rule was written: for all 108 sides whose own source sent
pitch positions, the y bands are exactly [keeper] + the formation's numbers, in order, 108 of 108. These tests pin
the derivation, and they pin the two ways it must refuse: bands that do not match the formation, and coordinates we
synthesized ourselves rather than read.
"""
import collections
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_expected_lineups as B  # noqa: E402


def side_of(formation, ys, measured=True, source='365scores', xs=None):
    xs = xs if xs is not None else [50] * len(ys)
    starters = [{'name_latin': 'p%d' % i, 'position': 'GK' if i == 0 else 'DF',
                 'x': xs[i], 'y': ys[i]} for i in range(len(ys))]
    return {'formation': formation, 'has_field_positions': measured, 'source': source, 'starters': starters}


def lines_of(side):
    B.attach_lines([{'home': side, 'away': None}])
    return [p['line'] for p in side['starters']]


class ALineIsReadFromThePitch(unittest.TestCase):
    def test_a_four_line_formation_keeps_its_four_lines(self):
        # the published 4-2-3-1 shape: keeper, four, two, three, one
        ys = [0, 25, 25, 25, 25, 50, 50, 75, 75, 75, 100]
        self.assertEqual(lines_of(side_of('4-2-3-1', ys)), [0, 1, 1, 1, 1, 2, 2, 3, 3, 3, 4])

    def test_the_line_is_a_rank_not_a_divisor(self):
        # a three-line side sits on 33/66/99 in the published file
        ys = [0, 33, 33, 33, 33, 66, 66, 66, 99, 99, 99]
        self.assertEqual(lines_of(side_of('4-3-3', ys)), [0, 1, 1, 1, 1, 2, 2, 2, 3, 3, 3])
        # y/25 happens to agree on that layout, which is exactly why it looks right: it is right only while a
        # source's lines sit on its own grid. A five-line side spaced on 20s collapses its first outfield line onto
        # the keeper under the divisor; the rank does not care where the bands sit.
        ys5 = [0, 20, 20, 20, 20, 40, 60, 60, 60, 60, 80]
        self.assertEqual(lines_of(side_of('4-1-4-1', ys5)), [0, 1, 1, 1, 1, 2, 3, 3, 3, 3, 4])
        self.assertEqual([int(y // 25) for y in ys5], [0, 0, 0, 0, 0, 1, 2, 2, 2, 2, 3])

    def test_a_line_that_arrives_a_few_units_apart_is_still_one_line(self):
        # the published 2026-12-10|17:45|ys:480291|ys:8687 away side: 3-3-1-3 with its three midfielders on 50,60,60
        ys = [0, 25, 25, 25, 50, 60, 60, 75, 100, 100, 100]
        self.assertEqual(lines_of(side_of('3-3-1-3', ys)), [0, 1, 1, 1, 2, 2, 2, 3, 4, 4, 4])

    def test_bands_that_do_not_match_the_formation_get_no_line(self):
        # six players on one line behind the keeper: this is not a 4-2-3-1, whatever the formation string says
        ys = [0, 25, 25, 25, 25, 25, 50, 50, 75, 75, 100]
        side = side_of('4-2-3-1', ys)
        self.assertEqual(lines_of(side), [None] * 11)
        self.assertTrue(all(p['line_source'] is None for p in side['starters']))

    def test_a_missing_coordinate_gets_no_line(self):
        ys = [0, 25, 25, 25, 25, 50, 50, 75, 75, 75, 100]
        ys[4] = None
        self.assertEqual(lines_of(side_of('4-2-3-1', ys)), [None] * 11)

    def test_coordinates_we_synthesized_do_not_become_a_line(self):
        # a side the overlay added: formation and eleven, no positions from the source. formation_pitch can place
        # it, but a line read off a pitch we drew is the formation string wearing a measurement's name.
        ys = [0, 25, 25, 25, 25, 50, 50, 75, 75, 75, 100]
        side = side_of('4-2-3-1', ys, measured=False, source='sofascore')
        self.assertEqual(lines_of(side), [None] * 11)

    def test_the_field_is_always_there_even_when_it_is_null(self):
        side = side_of('4-2-3-1', [0] * 11, measured=False)
        lines_of(side)
        for p in side['starters']:
            self.assertIn('line', p)
            self.assertIn('line_source', p)

    def test_a_side_with_no_eleven_is_left_alone(self):
        side = {'formation': '4-4-2', 'has_field_positions': True, 'source': '365scores', 'starters': []}
        with_line, without = B.attach_lines([{'home': side, 'away': None}])
        self.assertEqual((with_line, without), (0, 0))


class ThePublishedFileGetsALineWhereverTheSourceSentPositions(unittest.TestCase):
    def test_published_file(self):
        path = os.path.join(ROOT, 'expected_lineups.json')
        if not os.path.exists(path):
            self.skipTest('no published expected_lineups.json in this checkout')
        with open(path, encoding='utf-8') as fh:
            doc = json.load(fh)
        with_line, without = B.attach_lines(doc['fixtures'])
        measured = unmeasured = 0
        for f in doc['fixtures']:
            for s in ('home', 'away'):
                side = f.get(s) or {}
                starters = side.get('starters') or []
                if len(starters) != 11:
                    continue
                lines = [p.get('line') for p in starters]
                if side.get('has_field_positions'):
                    measured += 1
                    self.assertTrue(all(l is not None for l in lines),
                                    '%s %s has positions and no line' % (f.get('match_key'), s))
                    # the keeper alone on line 0, and no line skipped
                    self.assertEqual(lines.count(0), 1)
                    self.assertEqual(sorted(set(lines)), list(range(max(lines) + 1)))
                else:
                    unmeasured += 1
                    self.assertTrue(all(l is None for l in lines),
                                    '%s %s has no source positions and a line anyway' % (f.get('match_key'), s))
        self.assertEqual(with_line, measured)
        self.assertEqual(without, unmeasured)
        self.assertGreater(measured, 0)


class TheCountsNameEverySource(unittest.TestCase):
    def test_by_source(self):
        a = side_of('4-2-3-1', [0, 25, 25, 25, 25, 50, 50, 75, 75, 75, 100])
        b = side_of('4-3-3', [0, 33, 33, 33, 33, 66, 66, 66, 99, 99, 99])
        c = side_of('4-2-3-1', [0, 25, 25, 25, 25, 50, 50, 75, 75, 75, 100],
                    measured=False, source='sofascore')
        B.attach_lines([{'home': a, 'away': b}, {'home': c, 'away': None}])
        got = B.by_source_counts([a, b, c])
        self.assertEqual(got['365scores'], {'sides': 2, 'starters': 22, 'with_line': 2})
        self.assertEqual(got['sofascore'], {'sides': 1, 'starters': 11, 'with_line': 0})

    def test_a_side_with_no_source_is_counted_under_unknown(self):
        got = B.by_source_counts([{'starters': []}])
        self.assertEqual(got, {'unknown': {'sides': 1, 'starters': 0, 'with_line': 0}})


if __name__ == '__main__':
    unittest.main()


class ThePositionComesFromTheLineThePitchIsDrawnFrom(unittest.TestCase):
    """Measured 2026-12-12 15:55 Cairo on the served `expected_lineups.json` (generated 13:52:13Z, 74 fixtures).

    The formation matched the source's own lines on **130 of 130** sides. The `position` printed under each name came
    from `member.position.id` and matched that formation on **15 of 130**. The screen draws the pitch from the
    coordinates and prints `position_ar` underneath, so a right pitch carried wrong words on 115 sides. These tests
    pin the one source: a field that describes the shape is derived from the field the shape is drawn from.
    """
    YS = [0, 25, 25, 25, 25, 50, 50, 75, 75, 75, 100]   # keeper, four, two, three, one

    def test_a_4_2_3_1_publishes_the_numbers_its_formation_states(self):
        side = side_of('4-2-3-1', self.YS)
        B.attach_lines([{'home': side, 'away': None}])
        got = collections.Counter(p['position'] for p in side['starters'])
        self.assertEqual((got['GK'], got['DF'], got['MF'], got['FW']), (1, 4, 5, 1))
        self.assertTrue(all(p['position_source'] == 'computed_line' for p in side['starters']))

    def test_a_source_position_that_disagrees_with_the_line_does_not_survive(self):
        # every man on the served 4-2-3-1 side could carry whatever `position.id` said; the line decides
        side = side_of('4-2-3-1', self.YS)
        for p in side['starters']:
            p['position'] = 'FW'
        B.attach_lines([{'home': side, 'away': None}])
        self.assertEqual([p['position'] for p in side['starters']],
                         ['GK', 'DF', 'DF', 'DF', 'DF', 'MF', 'MF', 'MF', 'MF', 'MF', 'FW'])
        self.assertEqual(side['starters'][-1]['position_ar'], 'الهجوم')

    def test_a_side_without_a_line_keeps_the_position_its_source_gave(self):
        # no measured pitch, no line - and no position invented from a formation string
        side = side_of('4-4-2', [0] * 11, measured=False)
        B.attach_lines([{'home': side, 'away': None}])
        self.assertEqual(side['starters'][0]['position'], 'GK')
        self.assertNotIn('position_source', side['starters'][0])


class RowsThatAverageToNearlyTheSameDepth(unittest.TestCase):
    """A predicted side's coordinates are averages, so one row can average to 66.0 and 67.8 and still be one row.

    Owner 2026-12-17 (measured on the published file of 17:42:41Z): `2026-12-24|15:00|ys:101766|ys:585662` home is a
    4-2-3-1 whose rows average to 10, 29.2, 48.5, 66.0, 67.8. Exact bands rejected it, so eleven players carried
    positions and not one carried a line - the pitch drew and the list under it was empty. The rows are still ordered
    back to front, so the shape is read from that order.
    """

    def test_a_row_that_averages_a_little_deeper_still_gets_its_line(self):
        ys = [10.0, 29.2, 29.2, 29.2, 29.2, 48.5, 48.5, 67.8, 66.0, 66.0, 67.8]
        side = {'formation': '4-2-3-1', 'has_field_positions': True,
                'starters': [{'name_ar': 'p%d' % i, 'x': 50.0, 'y': y} for i, y in enumerate(ys)]}
        lines = B.lines_from_y(side)
        self.assertIsNotNone(lines)
        self.assertEqual(1, lines.count(0))
        self.assertEqual(sorted(set(lines)), list(range(max(lines) + 1)))
        self.assertEqual([4, 2, 3, 1], [lines.count(i) for i in range(1, 5)])

    def test_a_row_whose_players_stand_on_two_depths_is_not_one_row(self):
        ys = [0, 25, 25, 25, 25, 25, 50, 50, 75, 75, 100]
        side = {'formation': '4-2-3-1', 'has_field_positions': True,
                'starters': [{'name_ar': 'p%d' % i, 'x': 50.0, 'y': y} for i, y in enumerate(ys)]}
        self.assertIsNone(B.lines_from_y(side))


class TheRowsTheSideItselfNames(unittest.TestCase):
    """When the averages drift across a row boundary, the side's own GK/DF/MF/FW words still say the shape.

    Owner 2026-12-17 (measured on the published file of 21:32:44Z): `2026-12-24|18:00|ys:103017|ys:797212` home is a
    predicted 5-3-2 whose defenders average to 25 and one of them to 50, and its midfielders to 50 and 75 - the depth
    order puts that defender with the midfielders, so the rows could not be cut. Both sides in that file carried
    positions and no line for this reason.
    """

    def test_a_defender_who_averages_into_the_midfield_still_stands_in_defence(self):
        ys = [0.0, 50.0, 25.0, 25.0, 25.0, 25.0, 50.0, 75.0, 50.0, 75.0, 100.0]
        pos = ['GK', 'DF', 'DF', 'DF', 'DF', 'DF', 'MF', 'MF', 'MF', 'FW', 'FW']
        side = {'formation': '5-3-2', 'has_field_positions': True,
                'starters': [{'name_ar': 'p%d' % i, 'x': 50.0, 'y': y, 'position': p}
                             for i, (y, p) in enumerate(zip(ys, pos))]}
        lines = B.lines_from_y(side)
        self.assertIsNotNone(lines)
        self.assertEqual([1, 5, 3, 2], [lines.count(i) for i in range(4)])

    def test_position_words_that_do_not_match_the_formation_get_no_line(self):
        pos = ['GK', 'DF', 'DF', 'DF', 'DF', 'DF', 'DF', 'MF', 'MF', 'FW', 'FW']
        ys = [0.0, 25.0, 25.0, 25.0, 50.0, 50.0, 50.0, 75.0, 75.0, 100.0, 100.0]
        side = {'formation': '4-2-3-1', 'has_field_positions': True,
                'starters': [{'name_ar': 'p%d' % i, 'x': 50.0, 'y': y, 'position': p}
                             for i, (y, p) in enumerate(zip(ys, pos))]}
        self.assertIsNone(B.lines_from_y(side))
