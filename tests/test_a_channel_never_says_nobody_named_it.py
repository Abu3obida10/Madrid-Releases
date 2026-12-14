"""A row that carries a channel cannot also say nobody named one.

2026-12-14 (parent 14:15 Cairo): six rows in match_channels.json carried `channel: تطبيق ثمانية` beside
`channel_state: not_yet` with a note saying the page named no channel - two facts contradicting each other on one row,
and the screen draws the channel. The value is real, so the channel stays and the state moves to announced; a source
nobody recorded is written as `unknown` with the gap stated, never guessed.
"""
import importlib.util
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))


def load():
    spec = importlib.util.spec_from_file_location('cm', os.path.join(ROOT, 'scripts', 'channel_merge.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


M = load()


class AChannelIsNeverContradicted(unittest.TestCase):
    def test_a_channel_beside_not_yet_becomes_announced(self):
        row = {'match_key': 'k', 'channel': 'تطبيق ثمانية', 'channel_state': 'not_yet'}
        self.assertEqual(M.apply_read_state(row, None), 'announced')
        self.assertEqual(row['channel_state'], 'announced')

    def test_an_unrecorded_source_is_written_as_unknown_not_invented(self):
        row = {'match_key': 'k', 'channel': 'تطبيق ثمانية', 'channel_state': 'not_yet'}
        M.apply_read_state(row, None)
        self.assertEqual(row['channel_provenance']['source'], 'unknown')
        self.assertIn('no record of the read', row['channel_provenance']['note'])

    def test_a_recorded_source_is_not_overwritten(self):
        row = {'match_key': 'k', 'channel': 'تطبيق ثمانية', 'channel_state': 'not_yet',
               'channel_provenance': {'source': 'ysscores match page', 'url': 'https://x'}}
        M.apply_read_state(row, None)
        self.assertEqual(row['channel_provenance']['source'], 'ysscores match page')

    def test_a_row_with_no_channel_still_goes_to_not_listed(self):
        row = {'match_key': 'k2', 'channel': None, 'channel_state': 'not_yet'}
        self.assertEqual(M.apply_read_state(row, {'read_at_utc': '2026-12-14T10:00:00Z'}), M.NOT_LISTED)

    def test_no_row_in_the_published_file_carries_a_channel_beside_not_yet(self):
        import json
        path = os.path.join(ROOT, 'match_channels.json')
        if not os.path.exists(path):
            self.skipTest('no published channels file here')
        bad = [r.get('match_key') for r in json.load(open(path, encoding='utf-8')).get('matches') or []
               if str(r.get('channel') or '').strip() and str(r.get('channel_state') or '') == 'not_yet']
        self.assertEqual(bad, [], 'a row that carries a channel cannot say nobody named one: %s' % bad[:6])


if __name__ == '__main__':
    unittest.main(verbosity=2)
