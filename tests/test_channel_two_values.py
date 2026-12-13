"""Two sources naming two channels: both values publish, nobody chooses.

Owner 2026-12-13 (parent): `match_channels.json` already allows this (`pairs[]` and `broadcasts[]` on 1051/1051 rows,
68 rows carrying more than one platform), so the shape needed no change. What was missing is that 13 of the 22 rows
the review found do not carry the second value as a pair at all, and the disagreement is not recorded on the row.

The rules: add the pair the source named, with its source, url and read time; record the disagreement in
`channel_values_conflict` (published + also_named); never touch a pair's `channel`, never rename a pair, never delete
one; and a second run adds nothing.
"""
import importlib.util
import json
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

_spec = importlib.util.spec_from_file_location('ctv', os.path.join(ROOT, 'scripts', 'channel_two_values.py'))
ctv = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ctv)

EVIDENCE = os.path.join(ROOT, 'pipeline', 'channel_two_values.json')


def row(key='2026-11-29|11:30|ys:8600|ys:8535', channel='StarzPlay', pairs=None):
    return {'match_key': key, 'date': key[:10], 'channel': channel,
            'pairs': pairs if pairs is not None else [{'channel': channel, 'commentator': None}],
            'broadcasts': [{'channel': channel, 'commentator': None}]}


def evidence(*rows):
    return {'rows': list(rows)}


def ev_row(key='2026-11-29|11:30|ys:8600|ys:8535', published='StarzPlay', other='stc tv'):
    return {'match_key': key, 'date': key[:10], 'status': 'conflict',
            'published_channel': published,
            'values': [
                {'source': ctv.PUBLISHED_LABEL, 'channel': published, 'sources_in_file': ['ys'],
                 'url': None, 'read_at': None, 'role': 'published'},
                {'source': 'goal', 'channel': other, 'url': 'https://example.test/goal', 'read_at': '2026-11-29T08:00:00Z',
                 'role': 'also_named'},
            ]}


class TwoValuesOnTheRow(unittest.TestCase):
    def test_the_second_value_becomes_its_own_pair_with_its_source(self):
        r = row()
        out = ctv.apply_to_rows([r], evidence(ev_row()))
        self.assertEqual(out['pairs_added'], 1)
        self.assertEqual(len(r['pairs']), 2)
        added = r['pairs'][1]
        self.assertEqual(added['channel'], 'stc tv')
        self.assertEqual(added['source_url'], 'https://example.test/goal')
        self.assertEqual(added['read_at_utc'], '2026-11-29T08:00:00Z')
        self.assertEqual(added['origin'], 'goal')
        self.assertTrue(added.get('channel_two_values'))

    def test_the_disagreement_is_written_on_the_row_with_both_values(self):
        r = row()
        ctv.apply_to_rows([r], evidence(ev_row()))
        conflict = r['channel_values_conflict']
        self.assertEqual(conflict['published'], 'StarzPlay')
        self.assertEqual([v['channel'] for v in conflict['also_named']], ['stc tv'],
                         'also_named carries the values that are not the published one')
        self.assertEqual(conflict['published'], 'StarzPlay',
                         'the published value is on the record too, in its own field')

    def test_no_pair_channel_is_ever_changed(self):
        r = row(pairs=[{'channel': 'StarzPlay', 'commentator': None}, {'channel': 'beIN 1', 'commentator': 'x'}])
        before = [p['channel'] for p in r['pairs']]
        ctv.apply_to_rows([r], evidence(ev_row()))
        self.assertEqual([p['channel'] for p in r['pairs']][:2], before)
        self.assertEqual(r['channel'], 'StarzPlay', 'the published channel is not the lane to change')

    def test_a_second_run_adds_nothing_and_rewrites_nothing(self):
        r = row()
        first = ctv.apply_to_rows([r], evidence(ev_row()))
        second = ctv.apply_to_rows([r], evidence(ev_row()))
        self.assertEqual(first['pairs_added'], 1)
        self.assertEqual(second['pairs_added'], 0)
        self.assertEqual(second['conflict_records_written'], 0)

    def test_the_review_file_adds_the_13_missing_pairs_once(self):
        # against the published feed, because the 13 is a fact about that file: 13 of the 22 rows do not carry the
        # second value as a pair. A synthetic feed has none of the existing pairs, so it would say 26 and prove
        # nothing about the real one.
        doc = json.load(open(EVIDENCE, encoding='utf-8'))
        feed = json.load(open(os.path.join(ROOT, 'match_channels.json'), encoding='utf-8'))
        rows = feed['matches']
        before_channels = [r.get('channel') for r in rows]
        first = ctv.apply_to_rows(rows, doc)
        self.assertEqual(len(doc['rows']), 22, 'the review found 22 rows where two sources name two channels')
        self.assertEqual(first['pairs_added'], 13, '13 of the 22 rows were missing the second value as a pair')
        self.assertEqual(first['conflict_records_written'], 22)
        self.assertEqual(first['rows_not_found'], [])
        second = ctv.apply_to_rows(rows, doc)
        self.assertEqual(second['pairs_added'], 0, 'a second run added a pair again')
        self.assertEqual(second['conflict_records_written'], 0)
        self.assertEqual([r.get('channel') for r in rows], before_channels,
                         'the lane changed a published channel')

    def test_a_row_the_evidence_names_and_the_feed_does_not_carry_is_reported(self):
        out = ctv.apply_to_rows([row()], evidence(ev_row(key='2099-01-01|00:00|ys:1|ys:2')))
        self.assertEqual(out['rows_not_found'], ['2099-01-01|00:00|ys:1|ys:2'])
        self.assertEqual(out['pairs_added'], 0)


if __name__ == '__main__':
    unittest.main()
