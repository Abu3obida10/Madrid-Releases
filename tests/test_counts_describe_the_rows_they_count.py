import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import ys_channel_layer as Y


class ACountIsDerivedFromTheListItCounts(unittest.TestCase):
    """Owner 2026-12-10 (parent): the published channel_ys_layer.json said `counts.rows: 60` over a list of 58,
    and `with_channel: 48` over 46. The fetch pass computes the counts from the list it is about to write, but an
    --apply run collapses rows (one ysscores page seen under two keys, two keys landing on one after a key
    migration, rows older than STALE_H) and wrote the file carrying the fetch pass's counts. A counter has to be
    derived from the list at the moment the list is written, so a shrink can never leave the number behind."""

    def test_counts_follow_the_list(self):
        layer = {'matches': [
            {'match_key': 'a', 'channel': 'بي إن سبورت 1', 'commentator': 'عصام الشوالي'},
            {'match_key': 'b', 'channel': 'الكأس 2', 'commentator': None},
            {'match_key': 'c', 'channel': None},
        ]}
        self.assertEqual(Y.recount(layer), {'rows': 3, 'with_channel': 2, 'with_commentator': 1})

    def test_a_shrunk_list_shrinks_the_counts(self):
        layer = {'matches': [{'match_key': 'a', 'channel': 'x', 'commentator': 'y'},
                             {'match_key': 'b', 'channel': 'x', 'commentator': 'y'}]}
        Y.recount(layer)
        layer['matches'] = layer['matches'][:1]
        self.assertEqual(Y.recount(layer), {'rows': 1, 'with_channel': 1, 'with_commentator': 1})

    def test_an_empty_layer_counts_zero_rather_than_missing(self):
        self.assertEqual(Y.recount({'matches': []}), {'rows': 0, 'with_channel': 0, 'with_commentator': 0})

    def test_the_apply_write_agrees_with_the_file_it_writes(self):
        """Two rows for one ysscores page collapse in --apply; the counts that land must describe what landed."""
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        Y.LAYER = os.path.join(d, 'channel_ys_layer.json')
        Y.CHANNELS = os.path.join(d, 'match_channels.json')
        Y.ADDITIONS = os.path.join(d, 'ys_layer_additions.json')
        row = {'match_key': 'k1', 'ys_match_id': '1', 'channel': 'A', 'commentator': 'X',
               'channel_state': 'listed', 'kickoff_utc': '2099-01-01T10:00:00Z', 'home': 'h', 'away': 'a',
               'competition': 'دوري', 'url': 'u', 'fetched_at': '2099-01-01T00:00:00Z', 'source': 'ysscores'}
        second = dict(row, match_key='k2')
        layer = {'schema': 1, 'updated': '2099-01-01T00:00:00Z',
                 'counts': {'rows': 60, 'with_channel': 48, 'with_commentator': 38},
                 'matches': [row, second]}
        pub = {'schema': 1, 'matches': [{'match_key': 'k1', 'kickoff_utc': '2099-01-01T10:00:00Z',
                                         'home_name_ar': 'h', 'away_name_ar': 'a', 'pairs': [],
                                         'channel_state': 'not_yet'}]}
        for path, doc in ((Y.LAYER, layer), (Y.CHANNELS, pub)):
            with open(path, 'w', encoding='utf-8') as f:
                json.dump(doc, f, ensure_ascii=False)

        Y.apply_layer({})

        with open(Y.LAYER, encoding='utf-8') as f:
            out = json.load(f)
        self.assertEqual(len(out['matches']), 1, 'the two rows for one page are one row')
        self.assertEqual(out['counts']['rows'], len(out['matches']))
        self.assertEqual(out['counts']['with_channel'], 1)
        self.assertEqual(out['counts']['with_commentator'], 1)


if __name__ == '__main__':
    unittest.main()
