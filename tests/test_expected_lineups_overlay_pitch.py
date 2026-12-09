"""A side the overlay added gets a drawn pitch, and no line.

Owner 2026-12-09 14:35 Cairo (parent). The four SofaScore sides are the two Egyptian fixtures; without x/y the
pitch screen draws an empty field. formation_pitch.place() lives inside side(), which runs before the overlay, and
the overlay replaces the side dict, so those sides never reached it. The coordinates are then computed from the
formation string - which is why the line a player stands on must stay absent: it would be the formation string
wearing a measurement's name.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_expected_lineups as B  # noqa: E402


def overlay_side(formation='4-2-3-1', n=11):
    return {'formation': formation, 'has_field_positions': False, 'source': 'sofascore',
            'starters': [{'name_latin': 'p%d' % i, 'position': 'GK' if i == 0 else 'DF',
                          'x': None, 'y': None} for i in range(n)]}


def measured_side(formation='4-2-3-1', ys=None):
    ys = ys or [0, 25, 25, 25, 25, 50, 50, 75, 75, 75, 100]
    return {'formation': formation, 'has_field_positions': True, 'source': '365scores',
            'starters': [{'name_latin': 'p%d' % i, 'position': 'GK' if i == 0 else 'DF',
                          'x': 50, 'y': ys[i]} for i in range(len(ys))]}


class AnOverlaySideGetsADrawnPitch(unittest.TestCase):
    def test_the_eleven_are_placed_and_the_side_still_says_it_has_no_source_positions(self):
        side = overlay_side()
        self.assertEqual(B.place_overlay_sides([{'home': side, 'away': None}]), 1)
        self.assertTrue(all(p['x'] is not None and p['y'] is not None for p in side['starters']))
        self.assertFalse(side['has_field_positions'])
        self.assertEqual(side.get('rows_source'), 'formation_string')

    def test_a_drawn_pitch_never_becomes_a_line(self):
        side = overlay_side()
        B.place_overlay_sides([{'home': side, 'away': None}])
        B.attach_lines([{'home': side, 'away': None}])
        self.assertTrue(all(p['line'] is None for p in side['starters']))
        self.assertTrue(all(p['line_source'] is None for p in side['starters']))

    def test_a_measured_side_is_not_touched(self):
        side = measured_side()
        before = [(p['x'], p['y']) for p in side['starters']]
        self.assertEqual(B.place_overlay_sides([{'home': side, 'away': None}]), 0)
        self.assertEqual([(p['x'], p['y']) for p in side['starters']], before)

    def test_a_365_side_missing_a_coordinate_is_not_papered_over(self):
        # a read defect on our own side stays visible instead of being filled with a drawn coordinate
        side = measured_side()
        side['starters'][4]['y'] = None
        self.assertEqual(B.place_overlay_sides([{'home': side, 'away': None}]), 0)
        self.assertIsNone(side['starters'][4]['y'])

    def test_a_side_with_no_eleven_is_left_alone(self):
        side = overlay_side(n=0)
        self.assertEqual(B.place_overlay_sides([{'home': side, 'away': None}]), 0)


if __name__ == '__main__':
    unittest.main()
