"""A live row that names a channel carries the registry's id for it, or says why it has none.

Owner 2026-12-07 (parent): the app could not pick a channel logo for a match in progress because match_live.json
rows carried channel_ar and no id at all. The id is resolved through the registry's own index, only when exactly
one row matches and that row is a real channel, so an ambiguous name or a row that is only a name leaves the id
empty with the reason on the row. These tests start from a row with no id and prove it moves.
"""
import importlib.util
import json
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
_spec = importlib.util.spec_from_file_location('resolve_channel_ids',
                                               os.path.join(ROOT, 'scripts', 'resolve_channel_ids.py'))
R = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(R)


class LiveRowChannelId(unittest.TestCase):
    def test_a_named_channel_gains_the_registry_id(self):
        rows = [{'match_key': 'k', 'channel_ar': 'بي إن سبورت 1', 'channel_id': None}]
        got = R.add_channel_ids(rows)
        self.assertEqual(got, 1)
        self.assertTrue(rows[0].get('channel_id'), 'a named channel kept no id')
        self.assertIn('exact registry name', rows[0].get('channel_id_source') or '')

    def test_a_row_that_is_only_a_name_keeps_no_id_and_says_why(self):
        reg = json.load(open(os.path.join(ROOT, 'channels_frequencies.json'), encoding='utf-8'))['channels']
        hollow = [c for c in reg if c.get('channel_id') and not (c.get('satellites') or []) and not c.get('platform')]
        if not hollow:
            self.skipTest('no name-only registry row to test the refusal with')
        rows = [{'match_key': 'k', 'channel_ar': hollow[0].get('channel_ar'), 'channel_id': None}]
        R.add_channel_ids(rows)
        self.assertIsNone(rows[0].get('channel_id'), 'a name-only registry row was published as a channel id')
        self.assertTrue(rows[0].get('channel_id_unresolved'), 'the refusal left no reason on the row')

    def test_the_served_live_file_names_no_channel_without_an_answer(self):
        rows = json.load(open(os.path.join(ROOT, 'match_live.json'), encoding='utf-8')).get('rows') or []
        bad = [r.get('match_key') for r in rows
               if r.get('channel_ar') and not r.get('channel_id') and not r.get('channel_id_unresolved')]
        self.assertEqual(bad, [], 'live rows name a channel with neither an id nor a reason: %r' % (bad[:5],))


if __name__ == '__main__':
    unittest.main()
