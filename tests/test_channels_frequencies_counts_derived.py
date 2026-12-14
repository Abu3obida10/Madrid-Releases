"""Every counter the channel registry publishes is computed from the file, at the moment it is written.

Owner 2026-12-13 (parent): `counts.channels` said 288 while the file carried 340 rows and `counts.discovered` said 207
while 259 rows were `discovered`. The block was written by hand and nothing recounted it against the file it
described. A number a reader can check against the rows is the only kind worth publishing; a key that cannot be
computed from the file is removed rather than left standing.
"""
import importlib.util
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
# 2026-12-14: the builder imports freq_sources by bare name, so loading it through a file spec without putting
# scripts/ on the path raised ModuleNotFoundError and this module never ran - the counts block had no test at all
# while it was publishing `lines: 124` over 115 published lines. A fixture has to carry what the step imports.
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

_spec = importlib.util.spec_from_file_location('bk', os.path.join(ROOT, 'scripts', 'build_kingofsat_channels.py'))
bk = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bk)


def doc():
    return {'counts': {'channels': 288, 'discovered': 207, 'names': 395, 'name_keys': 395,
                       'lines_note': 'a note is history, not a counter'},
            'channels': [
                {'channel_id': 'a', 'kind': 'tv', 'satellites': [{'position': '7.0W'}], 'in_our_data': True,
                 'source_count': 2, 'status': 'confirmed'},
                {'channel_id': 'b', 'kind': 'discovered', 'platform': 'unknown', 'satellites': []},
                {'channel_id': 'c', 'kind': 'discovered', 'platform': 'unknown'},
                {'channel_id': 'd', 'kind': 'app', 'app_only': True},
                {'channel_id': 'e', 'kind': 'both', 'satellites': [{'position': '13.0E'}, {'position': '7.3W'}]},
                {'channel_id': 'f', 'kind': 'terrestrial'},
            ]}


class TheCountsAreDerived(unittest.TestCase):
    def test_every_counter_matches_the_rows_it_describes(self):
        c = bk.recount(doc())
        self.assertEqual(c['channels'], 6)
        self.assertEqual(c['discovered'], 2)
        self.assertEqual(c['lines'], 3)
        self.assertEqual(c['with_frequency'], 2)
        self.assertEqual(c['app_only'], 1)
        self.assertEqual(c['terrestrial'], 1)
        self.assertEqual(c['both'], 1)
        self.assertEqual(c['tv'], 1)
        self.assertEqual(c['in_our_data'], 1)
        self.assertEqual(c['with_two_sources'], 1)
        self.assertEqual(c['verified_in_round'], 1)

    def test_a_counter_the_file_cannot_produce_is_removed(self):
        c = bk.recount(doc())
        for k in ('names', 'name_keys', 'name_groups_with_more_than_one_spelling'):
            self.assertNotIn(k, c, '%s cannot be computed from `channels`, so it cannot be published' % k)
        self.assertIn('lines_note', c, 'a note is history, not a counter')
        self.assertTrue(c.get('counts_derived'))

    def test_a_stale_number_is_overwritten_not_kept(self):
        c = bk.recount(doc())
        self.assertNotEqual(c['channels'], 288, 'the hand-written number survived the recount')
        self.assertNotEqual(c['discovered'], 207)


if __name__ == '__main__':
    unittest.main()
