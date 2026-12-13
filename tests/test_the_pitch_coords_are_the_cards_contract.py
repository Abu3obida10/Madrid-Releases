"""The card's pitch in one place, and the one function that converts into it.

Pipeline parent 2026-12-11. `pitch_coords.normalise` has existed since 2026-12-10 15:17 and had no test and no
importer, while `backfill_confirmed_lineups` carried its own narrower copy of the same test. A function nobody
calls is not code, it is a comment with syntax - so it is called now, and this pins what it does.

The contract, from `LineupsSection.kt` through `pitch_coords`' own docstring: x is the width, y is the depth from
the side's own goal line, both on 0..100, and the two teams mirror into the halves of one 100-tall box
(`fy = 100 - y/2` for the side defending the bottom, `y/2` for the other). So `y/2` is the half, not a bug.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, 'scripts'))

import pitch_coords as P  # noqa: E402
import write_confirmed_lineups as W  # noqa: E402


class TheCardsContract(unittest.TestCase):

    def test_a_unit_square_is_scaled_and_swapped(self):
        """The depth is in x on those sources, so x becomes the card's y and y its x."""
        self.assertEqual(P.normalise(0.1, 0.5), (50.0, 10.0))
        self.assertEqual(P.normalise(0.89, 0.11), (11.0, 89.0))

    def test_the_edges_of_the_unit_square_land_on_the_edges_of_the_card(self):
        """0 stays 0 and 1 becomes 100 - the pair the decimal multiplication is most likely to break.

        Owner 2026-12-13 (parent 03:49Z). A coordinate of exactly 0 must not drift above the touchline and exactly 1
        must reach the far one; `round(x * 100, 2)` on 0 and 1 is where a scale gets that wrong.
        """
        self.assertEqual(P.normalise(1, 0), (0.0, 100.0))
        self.assertEqual(P.normalise(0, 1), (100.0, 0.0))
        self.assertEqual(P.normalise(1, 1), (100.0, 100.0))
        self.assertEqual(P.normalise(0, 0), (0.0, 0.0))

    def test_a_pitch_already_on_0_to_100_is_left_alone(self):
        self.assertEqual(P.normalise(20, 40), (20, 40))
        self.assertEqual(P.normalise(0, 0), (0, 0))

    def test_a_pair_outside_both_conventions_is_refused_rather_than_guessed(self):
        for x, y in ((None, 10), (10, None), (-1, 50), (150, 50), (True, 10), ('10', 10)):
            self.assertEqual(P.normalise(x, y), (None, None), (x, y))

    def test_the_writer_hands_the_card_the_converted_pair(self):
        row = W.player({'x': 0.1, 'y': 0.5, 'name_latin': 'A'})
        self.assertEqual((row['x'], row['y']), (50.0, 10.0))
        self.assertEqual(row['name_latin'], 'A')

    def test_a_writer_refuses_a_pair_it_cannot_place(self):
        row = W.player({'x': None, 'y': 0.5})
        self.assertIsNone(row['x'])
        self.assertIsNone(row['y'])


if __name__ == '__main__':
    unittest.main()
