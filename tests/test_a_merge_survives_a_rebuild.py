"""A `merged_into` decision survives the registry being rebuilt.

parent instructed, 2026-12-15: the channels lane rebuilds `channels_frequencies.json` every cycle. A field that is
not carried forward is born again as null, and a tombstone that comes back null makes the id test refuse every push
for a merge that is still correct. The test rebuilds twice and asks the second build the same question.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_kingofsat_channels as b  # noqa: E402


SHARED_LINE = {'satellite': 'Hispasat 30W-5', 'position': '30.0W', 'frequency': 12360.3, 'polarity': 'H',
               'symbol_rate': 27500, 'freq_source': 'directory', 'sources': ['directory']}


def ours():
    # owner 2026-12-17 (parent): a merge stands on one transponder both rows record, so the two rows meant to stay
    # merged carry the same one. `orphan1` points at a channel that is gone and needs no line.
    return {'channels': [
        {'channel_id': 'live1', 'channel_ar': 'Live 1', 'kind': 'tv', 'satellites': [dict(SHARED_LINE)]},
        {'channel_id': 'dead1', 'channel_ar': 'Dead 1', 'kind': 'tv', 'merged_into': 'live1',
         'satellites': [dict(SHARED_LINE)]},
        {'channel_id': 'orphan1', 'channel_ar': 'Orphan 1', 'kind': 'discovered', 'merged_into': 'gone9',
         'satellites': []},
    ]}


def side():
    return {'our_channels': [
        {'channel_id': 'live1', 'source_count': 0}, {'channel_id': 'dead1', 'source_count': 0},
        {'channel_id': 'orphan1', 'source_count': 0}]}


class MergeSurvives(unittest.TestCase):
    def test_the_pointer_is_carried_and_a_dangling_one_is_dropped(self):
        first = b.annotate(ours(), side())
        b.carry_merged_into(ours(), first)
        second = json.loads(json.dumps(first))
        b.carry_merged_into(first, second)
        by = {c['channel_id']: c for c in second['channels']}
        self.assertEqual(by['dead1'].get('merged_into'), 'live1')
        self.assertNotIn('merged_into', by['orphan1'])
        self.assertIn('merged_into_dropped', by['orphan1'])


if __name__ == '__main__':
    unittest.main()
