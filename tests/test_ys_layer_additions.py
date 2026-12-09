"""A row read by hand for a fixture the refresh can never reach again must survive every refresh.

Owner 2026-12-09 03:04 Cairo (parent): two rows won from ysscores match pages were sitting in a working copy, and a
data patch into channel_ys_layer.json would be overwritten by the next refresh. "What gets added in a way that
disappears in half an hour is not added."

The layer is a rolling window: apply_layer drops every row whose kickoff is more than STALE_H (30h) old. So the rows
that ride data/ys_layer_additions.json are only the ones inside that window; a read of a fixture older than that is
recorded in data/ys_past_reads.json, which no pipeline code writes.
"""
import contextlib
import datetime as dt
import io as _io
import json
import os
import tempfile
import unittest
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'scripts'))

import ys_channel_layer

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def write_json(path, obj):
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(obj, f, ensure_ascii=False)


def recent_row(key='2026-12-09|19:00|ys:1|ys:2'):
    kickoff = (dt.datetime.utcnow() - dt.timedelta(hours=1)).strftime('%Y-%m-%dT%H:%M:00Z')
    return {'match_key': key, 'ys_match_id': '1', 'url': 'https://www.ysscores.com/ar/match/1/x',
            'home': 'لوزان', 'away': 'سيون', 'competition': 'الدوري السويسري', 'kickoff_utc': kickoff,
            'fetched_at': '2026-12-09T00:23:21Z', 'source': 'ysscores', 'channel': 'قناة تجريبية'}


class Merge(unittest.TestCase):
    def test_a_missing_row_is_added(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, 'add.json')
            write_json(p, {'schema': 1, 'rows': [recent_row()]})
            have, added = ys_channel_layer.merge_additions({}, p)
            self.assertEqual(added, 1)
            self.assertIn('2026-12-09|19:00|ys:1|ys:2', have)

    def test_a_stored_row_is_never_replaced(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, 'add.json')
            write_json(p, {'schema': 1, 'rows': [recent_row()]})
            stored = {'match_key': '2026-12-09|19:00|ys:1|ys:2', 'channel': 'قناة أحدث',
                      'fetched_at': '2026-12-09T09:00:00Z'}
            have, added = ys_channel_layer.merge_additions({stored['match_key']: stored}, p)
            self.assertIs(have[stored['match_key']], stored)
            self.assertEqual(added, 0)

    def test_the_shipped_files_are_honest(self):
        # the additions file may only carry rows inside the retention window
        with open(os.path.join(ROOT, 'data', 'ys_layer_additions.json'), encoding='utf-8') as f:
            add = json.load(f)
        cutoff = (dt.datetime.utcnow() - dt.timedelta(hours=ys_channel_layer.STALE_H)).strftime('%Y-%m-%dT%H:%M:%SZ')
        for r in add.get('rows') or []:
            self.assertGreaterEqual(r.get('kickoff_utc') or '', cutoff, r.get('match_key'))
            self.assertTrue(r.get('url') and r.get('fetched_at'), r.get('match_key'))
        # every past read carries its page and its read time, because that record is the only copy
        with open(os.path.join(ROOT, 'data', 'ys_past_reads.json'), encoding='utf-8') as f:
            past = json.load(f)
        self.assertTrue(past.get('reads'))
        for r in past['reads']:
            self.assertTrue(r.get('url') and r.get('ys_match_id') and r.get('fetched_at'), r.get('match_key'))
            self.assertLess(r.get('kickoff_utc') or '', cutoff, r.get('match_key'))

    def test_the_apply_path_gives_the_rows_back_when_the_layer_lost_them(self):
        """The wiring test: a layer file emptied of every row must come back with the hand-read row in it.

        Same failure the carry_index defect had - the merge function can be right and the caller can still never
        call it. So this drives apply_layer, the code the cycle runs, and reads the file it wrote.
        """
        with tempfile.TemporaryDirectory() as d:
            layer_p = os.path.join(d, 'channel_ys_layer.json')
            write_json(layer_p, {'schema': 1, 'matches': []})
            add_p = os.path.join(d, 'add.json')
            row = recent_row()
            write_json(add_p, {'schema': 1, 'rows': [row]})
            ch_p = os.path.join(d, 'match_channels.json')
            write_json(ch_p, {'schema': 1, 'updated': '2026-12-09T00:00:00Z', 'matches': [{
                'match_key': row['match_key'], 'kickoff_utc': row['kickoff_utc'],
                'home': 'لوزان', 'away': 'سيون', 'home_name_ar': 'لوزان', 'away_name_ar': 'سيون',
                'competition': 'الدوري السويسري'}]})
            old = (ys_channel_layer.LAYER, ys_channel_layer.CHANNELS, ys_channel_layer.NAME_LOG,
                   ys_channel_layer.ADDITIONS)
            ys_channel_layer.LAYER, ys_channel_layer.CHANNELS = layer_p, ch_p
            ys_channel_layer.NAME_LOG = os.path.join(d, 'ys_name_match_log.json')
            ys_channel_layer.ADDITIONS = add_p
            out = _io.StringIO()
            try:
                with contextlib.redirect_stdout(out):
                    ys_channel_layer.apply_layer([])
            finally:
                (ys_channel_layer.LAYER, ys_channel_layer.CHANNELS, ys_channel_layer.NAME_LOG,
                 ys_channel_layer.ADDITIONS) = old
            self.assertNotIn('no layer rows to apply', out.getvalue())
            with open(layer_p, encoding='utf-8') as f:
                back = json.load(f)
            keys = {r['match_key'] for r in back.get('matches') or []}
            self.assertIn(row['match_key'], keys, out.getvalue())
            with open(ch_p, encoding='utf-8') as f:
                pub = json.load(f)
            self.assertEqual(pub['matches'][0].get('channel'), 'قناة تجريبية', out.getvalue())


if __name__ == '__main__':
    unittest.main()
