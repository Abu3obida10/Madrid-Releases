"""A side with a formation and no positions still gets a pitch, because the card draws from x/y alone.

Owner 2026-12-08 (parent). `LineupsSection.kt` reads `left = x/100*width` and `fy = 100 - y/2`, and a starter with no
pair goes into `unplaced` and renders as a column. sofascore sends a formation and an XI and no positions, which is
exactly the four Egyptian fixtures of 2026-12-08: 88 starters, no coordinates. These tests pin the grid the computed
side lands on, and that a measured side is never touched.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_expected_lineups as B  # noqa: E402
import formation_pitch as F  # noqa: E402
import merge_lineups_export as M  # noqa: E402


def player(pos, name='لاعب'):
    return {'position': pos, 'name_ar': name, 'x': None, 'y': None}


def side_4231():
    # one dict per player: a list of equal dicts is a list of the same player, and a test built on that passes
    # whatever the code does
    return {'formation': '4-2-3-1', 'rows_source': 'formation_string',
            'starters': ([player('GK')] + [player('DF') for _ in range(4)]
                         + [player('MF') for _ in range(5)] + [player('FW')])}


class Grid(unittest.TestCase):
    def test_a_formation_without_positions_is_placed_row_by_row(self):
        s = side_4231()
        placed, approximate = F.place(s)
        self.assertEqual((11, False), (placed, approximate))
        ys = [p['y'] for p in s['starters']]
        self.assertEqual([0, 25, 25, 25, 25, 50, 50, 75, 75, 75, 100], [int(y) for y in ys])
        self.assertEqual(50, s['starters'][0]['x'])          # the keeper on the centre of his line
        self.assertFalse(s['rows_approximate'])
        self.assertEqual('formation_string', s['rows_source'])

    def test_a_row_spreads_across_the_width_without_standing_on_the_touchline(self):
        s = side_4231()
        F.place(s)
        back_four = [p['x'] for p in s['starters'][1:5]]
        self.assertEqual([20.0, 40.0, 60.0, 80.0], back_four)
        self.assertTrue(all(0 < x < 100 for p in s['starters'] for x in [p['x']]))

    def test_a_side_that_already_has_positions_is_left_alone(self):
        s = {'formation': '4-4-2', 'starters': [{'x': 50, 'y': 0, 'position': 'GK'}]}
        self.assertEqual((0, False), F.place(s))
        self.assertEqual((50, 0), (s['starters'][0]['x'], s['starters'][0]['y']))

    def test_no_formation_falls_back_to_the_position_codes_and_says_so(self):
        s = {'formation': None, 'starters': [player('GK'), player('DF'), player('DF'),
                                             player('MF'), player('FW')]}
        placed, approximate = F.place(s)
        self.assertEqual(5, placed)
        self.assertTrue(approximate)
        self.assertTrue(s['rows_approximate'])
        self.assertEqual(0, s['starters'][0]['y'])
        self.assertEqual(100, s['starters'][-1]['y'])

    def test_a_formation_that_does_not_describe_the_eleven_falls_back_and_says_so(self):
        # ten men and a 4-4-2: the formation describes eight of them, so the rows come from the position codes
        s = {'formation': '4-4-2', 'starters': [player('GK')] + [player('DF') for _ in range(6)]
                                            + [player('MF') for _ in range(3)]}
        placed, approximate = F.place(s)
        self.assertEqual(10, placed)
        self.assertTrue(approximate)


class PagePositions(unittest.TestCase):
    def test_the_position_the_page_sends_is_read(self):
        # 365scores sends yardFormation: fieldSide is the width, fieldLine the depth from the side's own goal line
        m = {'id': 1, 'position': {'id': 1}, 'yardFormation': {'fieldSide': 25, 'fieldLine': 50}}
        p = B.player(m, {})
        self.assertEqual((25, 50), (p['x'], p['y']))

    def test_a_member_without_a_page_position_is_left_for_the_formation(self):
        p = B.player({'id': 1, 'position': {'id': 1}}, {})
        self.assertEqual((None, None), (p['x'], p['y']))

    def test_a_page_value_off_the_pitch_is_not_read(self):
        m = {'id': 1, 'position': {'id': 1}, 'yardFormation': {'fieldSide': 250, 'fieldLine': 50}}
        self.assertEqual((None, None), (B.player(m, {})['x'], B.player(m, {})['y']))


class Writers(unittest.TestCase):
    def test_the_export_row_carries_a_pitch_the_card_can_draw(self):
        entry = {'match_key': 'k', 'sides': {'home': side_4231()}}
        out = M.fixture_entry(entry)
        self.assertEqual(11, len([p for p in out['home']['starters'] if p['x'] is not None]))
        self.assertEqual([0, 25, 50, 75, 100], [int(y) for y in sorted({p['y'] for p in out['home']['starters']})])


if __name__ == '__main__':
    unittest.main()
