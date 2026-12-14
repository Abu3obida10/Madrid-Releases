"""`ops`/`set_fields`: a named field on a named fixture, applied only when `from` is what the file holds.

2026-12-14 (parent 14:14 Cairo): the channels lane hands its corrections over as `ops` - 22 operations, 35 field
changes, a `from` beside every `to` - and no applier in this repo read that shape. Two things have to hold: a `from`
that does not match the file is a refusal that changes nothing, and a patch whose only changes are set_fields is
actually written (the save was gated on rekeys and appends, so 35 changes were applied in memory and dropped).
"""
import importlib.util
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))


def load():
    spec = importlib.util.spec_from_file_location(
        'amcp', os.path.join(ROOT, 'scripts', 'apply_match_channels_patch.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


A = load()
KEY = '2026-12-14|02:07|ys:7807|ys:6578'


def feed():
    return {'matches': [{'match_key': KEY, 'channel': None, 'channel_state': 'not_yet'},
                        {'match_key': '2026-12-14|14:00|ys:1531341|ys:6353', 'channel': 'بي إن سبورت 1'}]}


def patch(changes, kind='set_fields'):
    return {'ops': [{'kind': kind, 'match_key': KEY, 'changes': changes}]}


class SetFields(unittest.TestCase):
    def test_a_matching_from_is_applied(self):
        f = feed()
        res = A.apply_patch(f, patch([{'field': 'channel', 'from': None, 'to': 'تطبيق ثمانية'}]))
        self.assertEqual(res['set_fields']['applied'], 1)
        self.assertEqual(f['matches'][0]['channel'], 'تطبيق ثمانية')
        self.assertEqual(res['problems'], [])

    def test_a_from_that_disagrees_is_refused_and_nothing_changes(self):
        f = feed()
        res = A.apply_patch(f, patch([{'field': 'channel', 'from': 'بي إن سبورت 1', 'to': 'تطبيق ثمانية'}]))
        self.assertEqual(res['set_fields']['applied'], 0)
        self.assertIsNone(f['matches'][0]['channel'], 'a refusal writes nothing')
        self.assertTrue(res['problems'])
        self.assertIn('the file holds', res['problems'][0])

    def test_a_row_the_file_does_not_carry_is_a_refusal(self):
        f = feed()
        p = {'ops': [{'kind': 'set_fields', 'match_key': '2026-01-01|00:00|ys:1|ys:2',
                      'changes': [{'field': 'channel', 'from': None, 'to': 'x'}]}]}
        res = A.apply_patch(f, p)
        self.assertEqual(res['set_fields']['applied'], 0)
        self.assertIn('no row carries this key', ' '.join(res['problems']))

    def test_an_unknown_op_kind_is_reported_rather_than_ignored(self):
        res = A.apply_patch(feed(), patch([{'field': 'channel', 'from': None, 'to': 'x'}], kind='replace_row'))
        self.assertTrue(any('unknown op kind' in p for p in res['problems']))

    def test_a_to_of_null_clears_the_field(self):
        f = feed()
        res = A.apply_patch(f, patch([{'field': 'channel_state', 'from': 'not_yet', 'to': None}]))
        self.assertEqual(res['set_fields']['applied'], 1)
        self.assertNotIn('channel_state', f['matches'][0])

    def test_the_real_patch_applies_with_no_refusal(self):
        import json
        path = os.path.join(ROOT, 'data', 'match_channels_patch_20261214_scope_and_reads.json')
        if not os.path.exists(path):
            self.skipTest('the patch is not in this tree')
        p = json.load(open(path, encoding='utf-8'))
        res = A.apply_patch(json.load(open(os.path.join(ROOT, 'match_channels.json'), encoding='utf-8')), p)
        self.assertEqual(res['problems'], [], 'the real patch must apply clean on the real tree')
        self.assertEqual(res['set_fields']['refused'], 0)
        # a second run of the same patch is the same content: nothing to change, nothing refused
        self.assertEqual(res['set_fields']['applied'], 0)
        self.assertEqual(res['set_fields']['already'], 35)


if __name__ == '__main__':
    unittest.main(verbosity=2)
