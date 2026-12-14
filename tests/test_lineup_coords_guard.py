"""A lineup side can be drawn from its coordinates, or the guard says why not.

Owner 2026-12-08 (parent). The card reads `left = x/100*width` and `fy = 100 - y/2` (home) or `y/2` (away): x is the
width, y is the depth from the side's own goal line, both on 0..100, and the y bands are the formation's rows.
Measured on the served files: the 365scores lane writes exactly that (42 of 42 sides form their formation's rows);
enetpulse and optaSdapi write the depth in x on a 0..1 square, which the card would draw transposed and crushed
against one edge (548 of 548 sides). A guard that passes the 548 and fails the 42 is a guard pointing the wrong way.
"""
import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import lineup_coords_guard as G  # noqa: E402


def side(formation='4-4-2', ys=None, width=(10, 25, 40, 55, 70, 85, 95), position='CB'):
    """Eleven starters: one y band per row (keeper first), spread across the width inside each band."""
    ys = ys if ys is not None else [0] + [25] * 4 + [50] * 4 + [75] * 2
    return {'formation': formation,
            'starters': [{'x': width[i % len(width)], 'y': y, 'position': position} for i, y in enumerate(ys)]}


def transposed(s):
    """The same side as a unit-pitch source writes it: depth in x on 0..1, width in y."""
    return {'formation': s['formation'],
            'starters': [{'x': p['y'] / 100.0, 'y': p['x'] / 100.0, 'position': p['position']}
                         for p in s['starters']]}


def doc(key='k|1', source='365scores', **sides):
    return {'match_key': key, 'lineup_source': source,
            'home': sides.get('home', side()), 'away': sides.get('away', side())}


class Run(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)

    def run_guard(self, docs):
        for i, d in enumerate(docs):
            with open(os.path.join(self.d, 'd%d.json' % i), 'w', encoding='utf-8') as f:
                json.dump(d, f)
        with contextlib.redirect_stdout(io.StringIO()):
            return G.main(['x', '--dir', self.d])

    def write(self, d):
        p = os.path.join(self.d, 'one.json')
        with open(p, 'w', encoding='utf-8') as f:
            json.dump(d, f)
        return p

    def test_a_side_whose_y_bands_are_its_formation_passes(self):
        self.assertEqual(self.run_guard([doc()]), 0)

    def test_the_served_365scores_shape_passes(self):
        # the ladder the 365scores lane writes: y on whole numbers, x spread inside the band
        ladder = [0, 25, 25, 25, 25, 50, 50, 50, 50, 75, 75]
        self.assertEqual(self.run_guard([doc(source='365scores', home=side('4-4-2', ladder))]), 0)

    def test_a_unit_pitch_is_a_defect_and_its_axes_are_named(self):
        # enetpulse and optaSdapi: 0..1, depth in x, width in y
        findings, _, _, _, _, _ = G.collect([self.write(doc(source='enetpulse', home=transposed(side())))])
        self.assertEqual(sorted(f[2] for f in findings), ['coords_axis', 'coords_scale'])

    def test_a_transposed_pitch_on_the_right_scale_is_still_a_defect(self):
        # the negative test that decides whether this guard guards: a healthy 365scores side with x and y swapped
        s = side()
        for p in s['starters']:
            p['x'], p['y'] = p['y'], p['x']
        findings, _, _, _, _, _ = G.collect([self.write(doc(home=s))])
        self.assertEqual([f[2] for f in findings], ['coords_axis'])

    def test_coordinates_that_do_not_form_the_formation_rows_are_a_defect(self):
        # eleven y values for a formation that asks for four rows, with the width spread wide enough that x is
        # not mistaken for the depth axis
        ys = [0, 10, 20, 30, 40, 50, 60, 70, 80, 90, 95]
        findings, _, _, _, _, _ = G.collect([self.write(doc(home=side('4-4-2', ys)))])
        self.assertEqual([f[2] for f in findings], ['coords_rows'])

    def test_a_missing_formation_is_named(self):
        findings, _, _, _, _, _ = G.collect([self.write(doc(home=side(None)))])
        self.assertEqual([f[2] for f in findings], ['no_formation'])

    def test_a_starter_with_no_coordinates_is_named(self):
        d = doc()
        d['home']['starters'][3] = {'position': 'CB'}
        findings, _, _, _, _, _ = G.collect([self.write(d)])
        self.assertIn('coords_missing', [f[2] for f in findings])

    def test_position_is_counted_and_never_a_finding(self):
        # 2859 of 6314 served players carry more than one role and 390 carry none: a field with several meanings
        # cannot place a player, and the guard reports the count instead of pretending to check it
        findings, multi, empty, _, _, _ = G.collect([self.write(doc(home=side(position='CDM,CM')))])
        self.assertEqual(findings, [])
        self.assertEqual(multi, 11)
        self.assertEqual(empty, 0)


class Shapes(unittest.TestCase):
    def test_a_shard_names_the_key_it_holds_the_row_under(self):
        shard = {'matches': {'2026-12-09|19:00|ys:1|ys:2': {'state': 'standard', 'source': {'name': '365scores'},
                                                            'lineup': {'home': side('4-3-3',
                                                                                    [0, 25, 25, 25, 50, 50, 50,
                                                                                     75, 75, 75])}}}}
        p = os.path.join(tempfile.mkdtemp(), 'lineups_20261209.json')
        with open(p, 'w', encoding='utf-8') as f:
            json.dump(shard, f)
        findings, _, _, sides, per_source, _ = G.collect([p])
        self.assertEqual(sides, 1)
        self.assertEqual(findings, [])

    def test_rows_of_reads_a_formation_and_refuses_a_non_formation(self):
        self.assertEqual(G.rows_of('4-4-2'), 4)
        self.assertEqual(G.rows_of('4-2-3-1'), 5)
        self.assertIsNone(G.rows_of(''))
        self.assertIsNone(G.rows_of('unknown'))

    def test_two_values_closer_than_the_band_are_one_line(self):
        self.assertEqual(G.bands([30.0, 30.4, 55.0]), 2)


if __name__ == '__main__':
    unittest.main()
