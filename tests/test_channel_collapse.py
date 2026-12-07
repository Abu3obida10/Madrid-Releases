"""One row per (match, channel), a specific channel over its generic parent, and the registry's kind.

Owner 2026-12-07: these are the shapes he catches by eye in the served file, so they are pinned here rather than
left to the next build.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import channel_merge as M  # noqa: E402

REG = [
    {'channel_id': 'beinsports', 'channel_ar': 'بي إن سبورت', 'kind': 'tv', 'satellites': []},
    {'channel_id': 'beinsports5', 'channel_ar': 'بي إن سبورت 5', 'kind': 'tv', 'satellites': [{'frequency': 10810}]},
    {'channel_id': 'thmanyah1', 'channel_ar': 'ثمانية 1', 'kind': 'tv', 'aliases_ar': ['قنوات ثمانية'],
     'satellites': [{'frequency': 11919}]},
    {'channel_id': 'thmanyah2', 'channel_ar': 'ثمانية 2', 'kind': 'tv', 'satellites': [{'frequency': 11919}]},
    {'channel_id': 'thmanyah3', 'channel_ar': 'ثمانية 3', 'kind': 'tv', 'satellites': [{'frequency': 11919}]},
    {'channel_id': 'thmanyahapp', 'channel_ar': 'تطبيق ثمانية', 'kind': 'app', 'app_only': True, 'satellites': []},
]


def doc(*matches):
    return {'matches': list(matches)}


def m(key, bcast, pairs=None):
    return {'match_key': key, 'broadcasts': bcast, 'pairs': pairs if pairs is not None else []}


class Collapse(unittest.TestCase):
    def test_same_channel_twice_collapses_and_keeps_the_commentator(self):
        d = doc(m('k', [
            {'channel': 'قنوات ثمانية', 'channel_id': 'thmanyah1', 'channel_kind': 'tv', 'sources': ['ysscores']},
            {'channel': 'Thmanyah 1', 'channel_id': None, 'channel_kind': 'app', 'commentator_ar': 'مشعل الشمري'},
        ]))
        st = M.collapse_one_row_per_channel(d, REG)
        rows = d['matches'][0]['broadcasts']
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['channel_id'], 'thmanyah1')
        self.assertEqual(rows[0]['commentator_ar'], 'مشعل الشمري')
        self.assertTrue(st['collapsed'] + st['parent_dropped'] + st['ids_repaired'] > 0)

    def test_generic_parent_dropped_next_to_its_own_channel(self):
        d = doc(m('k', [
            {'channel': 'بي إن سبورت', 'channel_id': 'beinsports', 'channel_kind': 'tv'},
            {'channel': 'بي إن سبورت 5', 'channel_id': 'beinsports5', 'channel_kind': 'tv'},
        ]))
        M.collapse_one_row_per_channel(d, REG)
        ids = [r['channel_id'] for r in d['matches'][0]['broadcasts']]
        self.assertEqual(ids, ['beinsports5'])

    def test_the_name_beats_a_valid_but_wrong_sibling_id(self):
        d = doc(m('k', [{'channel': 'ثمانية 3', 'channel_id': 'thmanyah2', 'channel_kind': 'app'}]))
        M.collapse_one_row_per_channel(d, REG)
        row = d['matches'][0]['broadcasts'][0]
        self.assertEqual(row['channel_id'], 'thmanyah3')
        self.assertEqual(row['channel_id_previous'], 'thmanyah2')
        self.assertEqual(row['channel_kind'], 'tv')

    def test_a_bare_platform_label_keeps_no_channels_id(self):
        d = doc(m('k', [{'channel': 'ثمانية', 'channel_id': 'thmanyah2', 'channel_kind': 'app'}]))
        M.collapse_one_row_per_channel(d, REG)
        row = d['matches'][0]['broadcasts'][0]
        self.assertIsNone(row['channel_id'])
        self.assertIn('names more than one channel', row['channel_id_state'])

    def test_a_bare_platform_row_is_absorbed_by_its_own_channel(self):
        d = doc(m('k', [
            {'channel': 'قنوات ثمانية', 'channel_id': 'thmanyah1', 'channel_kind': 'tv'},
            {'channel': 'ثمانية', 'channel_id': 'thmanyah2', 'channel_kind': 'app', 'sources': ['saudidory']},
        ]))
        M.collapse_one_row_per_channel(d, REG)
        rows = d['matches'][0]['broadcasts']
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['channel_id'], 'thmanyah1')
        self.assertIn('saudidory', rows[0]['sources'])

    def test_pairs_are_collapsed_by_the_same_rule(self):
        d = doc(m('k', [], [
            {'channel': 'ثمانية 1', 'channel_id': 'thmanyah1', 'channel_kind': 'app'},
            {'channel': 'قنوات ثمانية', 'channel_id': 'thmanyah1', 'channel_kind': 'tv'},
        ]))
        M.collapse_one_row_per_channel(d, REG)
        rows = d['matches'][0]['pairs']
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['channel_kind'], 'tv')

    def test_no_registry_no_collapse(self):
        d = doc(m('k', [{'channel': 'x', 'channel_id': 'y'}, {'channel': 'x', 'channel_id': 'y'}]))
        st = M.collapse_one_row_per_channel(d, [])
        self.assertEqual(len(d['matches'][0]['broadcasts']), 2)
        self.assertEqual(st['rows_after'], 0)


if __name__ == '__main__':
    unittest.main()
