"""The shards written before the conversion existed are rewritten from their own structure.

Owner 2026-12-18 (parent 18:37 Cairo): 708 of 1008 sides drew a broken pitch - the coordinates were a unit square and
the axes were swapped. The conversion has lived in `pitch_coords.normalise` since 2026-12-08 and every writer calls
it, but a shard is written once and read for ever, so the 700 sides written before it kept their unit square. The
guard measured them until `normalise_shard_coordinates.py` rewrote them: sides 1078 | failing 708 -> failing 10.

Which conversion a side needs is decided by the side's own structure - which axis carries the formation's rows - so a
side whose shape cannot be proven is left exactly as it is.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import normalise_shard_coordinates as N  # noqa: E402


def side(formation, pairs):
    return {'formation': formation,
            'starters': [{'name_ar': 'p%d' % i, 'x': x, 'y': y} for i, (x, y) in enumerate(pairs)]}


def four_three_three_swapped():
    """A 4-3-3 as enetpulse sends it: x is the depth (five rows), y is the width, both on 0..1."""
    pairs = [(0.0, 0.5)]
    for row_x, n in ((0.25, 4), (0.5, 3), (0.75, 3)):
        for i in range(n):
            pairs.append((row_x, round(0.1 + 0.8 * (i + 1) / (n + 1), 2)))
    return side('4-3-3', pairs)


class TheConversionIsDecidedByTheRowCount(unittest.TestCase):
    def test_a_side_whose_x_carries_the_rows_is_transposed(self):
        s = four_three_three_swapped()
        self.assertEqual('swap', N.decide(s))
        N.convert(s, 'swap')
        xs = [p['x'] for p in s['starters']]
        ys = [p['y'] for p in s['starters']]
        self.assertTrue(all(0 <= v <= 100 for v in xs + ys))
        self.assertEqual(4, N.bands(ys))       # 4-3-3 asks for four rows, keeper included
        self.assertEqual('swap', s['coords_normalised'])

    def test_a_side_whose_y_already_carries_the_rows_only_needs_the_scale(self):
        pairs = [(0.5, 0.0)]
        for row_y, n in ((0.25, 4), (0.5, 3), (0.75, 3)):
            for i in range(n):
                pairs.append((round(0.1 + 0.8 * (i + 1) / (n + 1), 2), row_y))
        s = side('4-3-3', pairs)
        self.assertEqual('scale', N.decide(s))
        N.convert(s, 'scale')
        self.assertEqual(4, N.bands([p["y"] for p in s["starters"]]))

    def test_a_side_already_on_the_card_pitch_is_left_alone(self):
        s = side('4-3-3', [(50, 0), (20, 25), (40, 25), (60, 25), (80, 25),
                           (30, 50), (50, 50), (70, 50), (20, 75), (50, 75), (80, 75)])
        self.assertIsNone(N.decide(s))

    def test_a_side_whose_shape_cannot_be_proven_is_left_alone(self):
        s = side('4-3-3', [(0.1, 0.1)] * 11)
        self.assertIsNone(N.decide(s))
