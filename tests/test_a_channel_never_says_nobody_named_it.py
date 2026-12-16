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

    def test_the_source_is_named_and_the_missing_part_is_named(self):
        """`unknown` understated it: the channel comes from the channel registry, and what was never recorded is
        which entry. The row names the source and the gap instead of saying nobody knows where the value came from."""
        row = {'match_key': 'k', 'channel': 'تطبيق ثمانية', 'channel_state': 'not_yet'}
        M.apply_read_state(row, None)
        self.assertEqual(row['channel_provenance']['source'], 'channel_registry')
        self.assertIn('was not recorded', row['channel_provenance']['note'])

    def test_no_row_in_the_published_file_still_says_the_source_is_unknown(self):
        import json
        path = os.path.join(ROOT, 'match_channels.json')
        if not os.path.exists(path):
            self.skipTest('no published channels file here')
        rows = json.load(open(path, encoding='utf-8')).get('matches') or []
        # 415 rows carry a channel and no provenance block at all - a wider gap than this fix, and asserting on it
        # here would make this test red for a reason it does not own. What it owns is the rows this fix touched:
        # none of them may still say the source is unknown.
        unknown = [r.get('match_key') for r in rows
                   if isinstance(r.get('channel_provenance'), dict)
                   and r['channel_provenance'].get('source') == 'unknown']
        self.assertEqual(unknown[:5], [], '%d row(s) still say the source is unknown' % len(unknown))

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
        # Owner 2026-12-16 16:44 (parent): a guard that catches one of two states is half a guard. A row that
        # carries a channel and says `not_checked` says the same lie as one that says `not_yet` - measured on main,
        # 2 rows did exactly that while this test was green:
        #   2026-12-10|14:45|ys:205687|ys:550433  channel «ثمانية 1»      state not_checked  channel_checked_utc null
        #   2026-12-15|17:30|ys:2530|ys:101915    channel «تطبيق ثمانية» state not_checked  channel_checked_utc null
        # The red is intended: it is the evidence that the guard works, not a break.
        bad = [r.get('match_key') for r in json.load(open(path, encoding='utf-8')).get('matches') or []
               if str(r.get('channel') or '').strip()
               and str(r.get('channel_state') or '') in ('not_yet', 'not_checked')]
        self.assertEqual(bad, [], 'a row that carries a channel cannot say nobody named one or that it was not '
                                  'checked: %s' % bad[:6])


if __name__ == '__main__':
    unittest.main(verbosity=2)
