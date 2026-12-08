"""One pitch for every lane: x is the width, y is the depth from the side's own goal line, both on 0..100.

Owner 2026-12-08 (parent). The card divides x by 100 and y by 2, so a lane that writes a unit square with the depth in
x is drawn transposed and crushed against one edge. These tests pin the conversion, and pin that both writers use it,
so no reader has to know which lane a side came from.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_lineups_day as D  # noqa: E402
import build_lineups_live as L  # noqa: E402
import pitch_coords as P  # noqa: E402


class Normalise(unittest.TestCase):
    def test_the_365scores_lane_passes_through_untouched(self):
        self.assertEqual(P.normalise(50, 25), (50, 25))
        self.assertEqual(P.normalise(0, 0), (0, 0))
        self.assertEqual(P.normalise(100, 75), (100, 75))

    def test_a_unit_pitch_is_transposed_and_scaled(self):
        # enetpulse and optaSdapi: depth in x on 0..1, width in y
        self.assertEqual(P.normalise(0.25, 0.5), (50, 25))
        self.assertEqual(P.normalise(0.0, 1.0), (100, 0))

    def test_a_pair_that_cannot_be_placed_carries_none(self):
        self.assertEqual(P.normalise(None, 3), (None, None))
        self.assertEqual(P.normalise(120, 50), (None, None))
        self.assertEqual(P.normalise(-1, 50), (None, None))
        self.assertEqual(P.normalise(True, 5), (None, None))
        self.assertEqual(P.normalise('50', 25), (None, None))


class Writers(unittest.TestCase):
    def test_the_day_shard_writer_speaks_the_card_contract(self):
        side = {'formation': '4-4-2', 'starters': [{'name_ar': 'ح', 'x': 0.25, 'y': 0.5}]}
        out = D.slim_side(side, photos=False)
        self.assertEqual((out['starters'][0]['x'], out['starters'][0]['y']), (50, 25))

    def test_the_day_shard_writer_leaves_the_365scores_pitch_alone(self):
        side = {'formation': '4-4-2', 'starters': [{'name_ar': 'ح', 'x': 50, 'y': 25}]}
        out = D.slim_side(side, photos=False)
        self.assertEqual((out['starters'][0]['x'], out['starters'][0]['y']), (50, 25))

    def test_the_day_shard_writer_leaves_players_without_coordinates_without_any(self):
        side = {'formation': '4-4-2', 'starters': [{'name_ar': 'ح'}]}
        out = D.slim_side(side, photos=False)
        self.assertNotIn('x', out['starters'][0])

    def test_the_live_writer_keeps_the_365scores_pitch_it_used_to_null(self):
        starters = [{'shirt_number': i, 'name_ar': 'لاعب', 'position': 'DF', 'x': 50, 'y': 25} for i in range(11)]
        out = L.side_out({'formation': '4-4-2', 'starters': starters}, 'الأهلي', 'k', 'home')
        self.assertTrue(out['has_field_positions'])
        self.assertEqual((out['starters'][0]['x'], out['starters'][0]['y']), (50, 25))

    def test_the_live_writer_places_a_unit_pitch_on_the_card(self):
        starters = [{'shirt_number': i, 'name_ar': 'لاعب', 'position': 'DF', 'x': 0.25, 'y': 0.5}
                    for i in range(11)]
        out = L.side_out({'formation': '4-4-2', 'starters': starters}, 'الأهلي', 'k', 'home')
        self.assertTrue(out['has_field_positions'])
        self.assertEqual((out['starters'][0]['x'], out['starters'][0]['y']), (50, 25))


if __name__ == '__main__':
    unittest.main()
