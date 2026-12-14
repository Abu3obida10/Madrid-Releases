#!/usr/bin/env python3
"""A scorer row comes out with its team name because the build reads the map, not because the test read it.

2026-12-13 (parent): the first version of this test asserted the JSON's own contents and the builder's source
text - it guarded the file, not the behaviour. A test that pins a string is not a guard. This one runs the
build's own `team_names_map()` over a copy of the maps and the build's own `re_resolve_names()` over a row, and
asserts the name that comes out is the one the build's map holds. Nothing here knows a team name by heart.
"""
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import scorer_row_names as S  # noqa: E402


def build_module():
    # the map loader lives in the shared module the build imports, so the test runs the build's own code without
    # executing the build itself
    return S


class TheBuildReadsTheMap(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        json.dump({'teams': [{'ys_team_id': 1, 'name_ar': 'فريق من الخريطة'}]},
                  open(os.path.join(self.dir, 'team_crests.json'), 'w', encoding='utf-8'))
        os.makedirs(os.path.join(self.dir, 'data'), exist_ok=True)
        shutil.copyfile(os.path.join(ROOT, 'data', 'team_names_fotmob_ar.json'),
                        os.path.join(self.dir, 'data', 'team_names_fotmob_ar.json'))

    def test_the_maps_are_both_read(self):
        names = build_module().team_names_map(self.dir)
        self.assertEqual(names.get('1'), 'فريق من الخريطة', 'the crests map is still read')
        self.assertTrue(names.get('9904'), 'the fotmob map is read as well')

    def test_a_row_from_the_fotmob_map_comes_out_named(self):
        names = build_module().team_names_map(self.dir)
        comps = [{'scorers': [{'fotmob_team_id': 9904, 'team_ar': None}], 'assists': []}]
        S.re_resolve_names(comps, names)
        self.assertEqual(comps[0]['scorers'][0]['team_ar'], names['9904'])
        self.assertTrue(comps[0]['scorers'][0]['team_ar'].strip())

    def test_a_row_outside_both_maps_stays_empty(self):
        names = build_module().team_names_map(self.dir)
        comps = [{'scorers': [{'fotmob_team_id': 424242, 'team_ar': None}], 'assists': []}]
        S.re_resolve_names(comps, names)
        self.assertFalse(comps[0]['scorers'][0]['team_ar'])


if __name__ == '__main__':
    unittest.main()
