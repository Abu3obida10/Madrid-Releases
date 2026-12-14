import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import forward_walk as F


def row(feed, state='single_source'):
    return {'match_key': 'k-%s-%s' % (feed, state), 'kickoff_state': state, 'source': {'feed': feed}}


class TheLayerCountsDescribeTheFileNotTheRun(unittest.TestCase):
    """Owner 2026-12-10 (parent): fixture_layer.json published `counts.rows: 47` over 173 rows, `by_feed`
    summing to 47 and `kickoff_state` to 47. The file is append-only and only `appended_last_run` was ever
    updated, so the counts described one run and were published as a fact about the file. Every count is now
    derived from the rows at write time; the run's own numbers live under `last_run`."""

    def test_every_count_is_derived_from_the_rows(self):
        layer = {'rows': [row('kickoff_map'), row('kickoff_map'), row('ys_live', 'corroborated')]}
        c = F.derive_counts(layer, {'appended': 3, 'refused': 0})
        self.assertEqual(c['rows'], 3)
        self.assertEqual(c['by_feed'], {'kickoff_map': 2, 'ys_live': 1})
        self.assertEqual(sum(c['kickoff_state'].values()), 3)
        self.assertEqual(c['last_run'], {'appended': 3, 'refused': 0})

    def test_a_row_with_no_feed_or_state_is_counted_not_dropped(self):
        layer = {'rows': [{'match_key': 'a'}, {'match_key': 'b', 'source': {}, 'kickoff_state': None}]}
        c = F.derive_counts(layer)
        self.assertEqual(c['rows'], 2)
        self.assertEqual(c['by_feed'], {'unknown': 2})
        self.assertEqual(c['kickoff_state'], {'unstated': 2})
        self.assertNotIn('last_run', c, 'no run was given, so nothing claims one')

    def test_the_written_file_agrees_with_itself_after_two_appends(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        path = os.path.join(d, 'fixture_layer.json')
        layer = {'schema': 'fixture-layer/1', 'rows': [row('kickoff_map')]}
        F.save_layer(path, layer, {'appended': 1, 'refused': 0})
        layer = json.load(open(path, encoding='utf-8'))
        layer['rows'].append(row('ys_live', 'corroborated'))
        layer['rows'].append(row('ys_live'))
        F.save_layer(path, layer, {'appended': 2, 'refused': 1})

        out = json.load(open(path, encoding='utf-8'))
        self.assertEqual(out['counts']['rows'], len(out['rows']))
        self.assertEqual(sum(out['counts']['by_feed'].values()), len(out['rows']))
        self.assertEqual(sum(out['counts']['kickoff_state'].values()), len(out['rows']))
        self.assertEqual(out['counts']['last_run'], {'appended': 2, 'refused': 1})
        self.assertNotIn('appended_last_run', out['counts'],
                         'a run number does not sit in the block that describes the file')


if __name__ == '__main__':
    unittest.main()
