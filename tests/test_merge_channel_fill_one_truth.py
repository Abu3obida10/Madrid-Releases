"""One row says one thing about its channel.

Owner 2026-12-09: `pairs` and `broadcasts` are written by different lanes and nothing joined them. The row
2026-12-09|13:00|ys:8153|ys:2015789 carried `channel_state: announced`, `broadcasts: []` and `channel_kind: none`
while its own `pairs` named الوطنية 2 - three facts, two of them saying there is no channel. The reader reads
`broadcasts` and `channel_state`, so the channel disappeared, and the shape test held the centre build.

The row's own channel list is the truth. Every field a reader switches on is derived from it, never the reverse.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import merge_channel_fill as M  # noqa: E402


def pair(channel, cid=None, kind=None):
    return {'channel': channel, 'channel_id': cid, 'channel_kind': kind, 'sources': ['ys']}


def row(key, pairs=None, broadcasts=None, state=None, kind=None):
    r = {'match_key': key, 'pairs': pairs or [], 'broadcasts': broadcasts or []}
    if state is not None:
        r['channel_state'] = state
    if kind is not None:
        r['channel_kind'] = kind
    return r


class AChannelInPairsIsAChannel(unittest.TestCase):
    def test_the_watania_row_gets_its_broadcast_and_its_state(self):
        doc = {'matches': [row('2026-12-09|13:00|ys:8153|ys:2015789',
                               pairs=[pair('الوطنية 2', 'watania-2')],
                               state='none', kind='none')]}
        got = M.one_truth_per_row(doc)
        m = doc['matches'][0]
        self.assertEqual(len(m['broadcasts']), 1)
        self.assertEqual(m['broadcasts'][0]['channel'], 'الوطنية 2')
        self.assertEqual(m['broadcasts'][0]['channel_id'], 'watania-2')
        self.assertEqual(m['channel_state'], 'announced')
        self.assertEqual(m['channel_kind'], 'tv')
        self.assertEqual(got['derived'], 1)
        self.assertEqual(got['stated'], 1)

    def test_a_no_source_row_with_a_real_broadcast_is_not_left_saying_none(self):
        for key in ('2026-12-06|14:30|ys:10189|ys:9789', '2026-12-06|16:30|ys:8232|ys:10269'):
            doc = {'matches': [row(key, pairs=[pair('MBC شاهد رياضة')], state='announced', kind='none')]}
            M.one_truth_per_row(doc)
            m = doc['matches'][0]
            self.assertEqual(len(m['broadcasts']), 1, key)
            self.assertEqual(m['channel_kind'], 'tv', key)


class NothingIsInvented(unittest.TestCase):
    def test_a_row_with_no_channel_anywhere_is_left_alone(self):
        doc = {'matches': [row('k', state='none', kind='none')]}
        got = M.one_truth_per_row(doc)
        self.assertEqual(doc['matches'][0]['broadcasts'], [])
        self.assertEqual(doc['matches'][0]['channel_state'], 'none')
        self.assertEqual(got['derived'], 0)

    def test_a_broadcast_that_already_exists_is_not_duplicated(self):
        doc = {'matches': [row('k', pairs=[pair('beIN 1', 'bein1')],
                               broadcasts=[{'channel': 'beIN 1', 'channel_kind': 'tv'}],
                               state='announced', kind='tv')]}
        got = M.one_truth_per_row(doc)
        self.assertEqual(len(doc['matches'][0]['broadcasts']), 1)
        self.assertEqual(got['derived'], 0)

    def test_two_kinds_are_counted_not_guessed(self):
        doc = {'matches': [row('k', pairs=[pair('A')],
                               broadcasts=[{'channel': 'A', 'channel_kind': 'tv'},
                                           {'channel': 'B', 'channel_kind': 'radio'}],
                               state='announced', kind='none')]}
        got = M.one_truth_per_row(doc)
        self.assertEqual(doc['matches'][0]['channel_kind'], 'none')
        self.assertEqual(got['kind_unresolved'], 1)


if __name__ == '__main__':
    unittest.main()
