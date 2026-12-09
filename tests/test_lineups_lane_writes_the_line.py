"""The lane writes the line, and it runs the file that ships.

Owner 2026-12-09 14:35 Cairo (parent). Two rules, and the second was only found while writing this:

- the row a player stands in is `line`, written once by the published build's own rule; the lane's row_index is
  line + 1 and never a second reading of `y`;
- the lane runs `cd /tmp && python3 build_dataset.py`, and running a script puts its own directory first on
  sys.path, so a bare `import name_script` loaded an older copy from /tmp while the copy beside the driver was the
  one that ships. `name_script` and `lineup_ids` are now loaded by path, and the first test fails if that ever goes
  back to a bare import.

The published-file test reads whatever the repo carries and counts; it does not pin today's 108, because the number
follows the data. What it pins is the rule: row_index is line + 1 wherever a line exists, and null wherever it does
not.
"""
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
LANE = os.path.join(ROOT, 'scripts', 'lineups_lane')
sys.path.insert(0, LANE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import lane_imports  # noqa: E402
import build_expected_lineups as B  # noqa: E402

name_script = lane_imports.lane_module('name_script')


def side(formation, ys, measured=True, source='365scores'):
    return {'formation': formation, 'has_field_positions': measured, 'source': source,
            'starters': [{'name_latin': 'p%d' % i, 'position': 'GK' if i == 0 else 'DF',
                          'x': None if ys[i] is None else 50, 'y': ys[i]} for i in range(len(ys))]}


MEASURED = [0, 25, 25, 25, 25, 50, 50, 75, 75, 75, 100]


class TheLaneRunsTheFileThatShips(unittest.TestCase):
    def test_name_script_comes_from_the_repo_lane_directory(self):
        self.assertEqual(os.path.dirname(os.path.abspath(name_script.__file__)), LANE)

    def test_the_driver_loads_the_two_lane_modules_by_path(self):
        with open(os.path.join(LANE, 'build_dataset.py'), encoding='utf-8') as fh:
            src = fh.read()
        self.assertIn("lane_imports.lane_module('name_script')", src)
        self.assertIn("lane_imports.lane_module('lineup_ids')", src)
        # a bare import would put the work directory's copy back in charge
        self.assertNotIn('\nimport name_script', src)
        self.assertNotIn('\nimport lineup_ids', src)

    def test_the_driver_writes_the_line_before_it_reads_one(self):
        with open(os.path.join(LANE, 'build_dataset.py'), encoding='utf-8') as fh:
            src = fh.read()
        self.assertIn('bel.attach_lines(', src)
        self.assertLess(src.index('bel.attach_lines('), src.index('name_script.apply_rows'))


class ARowComesFromTheLine(unittest.TestCase):
    def test_a_measured_side_gets_line_plus_one(self):
        s = side('4-2-3-1', MEASURED)
        f = {'home': s, 'away': None}
        B.attach_lines([f])
        name_script.apply_rows(f)
        self.assertEqual([p['line'] for p in s['starters']], [0, 1, 1, 1, 1, 2, 2, 3, 3, 3, 4])
        self.assertEqual([p['row_index'] for p in s['starters']], [1, 2, 2, 2, 2, 3, 3, 4, 4, 4, 5])

    def test_an_overlay_side_with_a_drawn_pitch_gets_no_row(self):
        s = side('4-2-3-1', [None] * 11, measured=False, source='sofascore')
        f = {'home': s, 'away': None}
        B.place_overlay_sides([f])
        B.attach_lines([f])
        name_script.apply_rows(f)
        self.assertTrue(all(p['x'] is not None and p['y'] is not None for p in s['starters']))
        self.assertTrue(all(p['line'] is None for p in s['starters']))
        self.assertTrue(all(p['row_index'] is None for p in s['starters']))
        self.assertTrue(all(p['row_label_ar'] is None for p in s['starters']))

    def test_a_side_whose_bands_do_not_match_its_formation_gets_no_row(self):
        s = side('4-2-3-1', [0, 25, 25, 25, 25, 25, 50, 50, 75, 75, 100])
        f = {'home': s, 'away': None}
        B.attach_lines([f])
        name_script.apply_rows(f)
        self.assertTrue(all(p['row_index'] is None for p in s['starters']))


class ThePublishedFileAgreesWithItself(unittest.TestCase):
    def test_row_index_follows_the_line_wherever_the_source_sent_positions(self):
        path = os.path.join(ROOT, 'expected_lineups.json')
        if not os.path.exists(path):
            self.skipTest('no published expected_lineups.json in this checkout')
        with open(path, encoding='utf-8') as fh:
            doc = json.load(fh)
        B.attach_lines(doc['fixtures'])
        with_line = without_line = 0
        for f in doc['fixtures']:
            name_script.apply_rows(f)
            for s in ('home', 'away'):
                sd = f.get(s) or {}
                starters = sd.get('starters') or []
                if not starters:
                    continue
                lines = [p.get('line') for p in starters]
                rows = [p.get('row_index') for p in starters]
                if all(l is not None for l in lines):
                    with_line += 1
                    self.assertEqual(rows, [l + 1 for l in lines])
                else:
                    without_line += 1
                    self.assertTrue(all(r is None for r in rows),
                                    '%s %s has no line and a row anyway' % (f.get('match_key'), s))
        self.assertGreater(with_line, 0)
        self.assertGreater(without_line, 0)


if __name__ == '__main__':
    unittest.main()
