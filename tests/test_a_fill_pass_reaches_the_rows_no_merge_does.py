"""A published row can carry fields no pass ever touched, and nothing in the file said so.

Pipeline parent 2026-12-11: `channel_merge.main()` splits the file into `rows` and `hidden_rows`, runs every pass on
`rows`, and then publishes `file_rows = rows + hidden_rows`. Measured on the served file: three rows named
«المغربية الرياضية» carried no channel id while the registry has it under the same folded name and the `pairs[]` row
on the same match carried it already - 245 of 1051 published rows skipped every pass, and a reader could not tell
that from a field that is genuinely empty.

The rule these tests hold: a pass that only fills may run on every row in the published file; a pass that can merge,
delete or rewrite may run only on the visible rows. So the fill pass must reach a hidden row, must not touch an entry
whose null is a recorded decision, must not remove anything, and must not guess a name the registry does not have.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'scripts'))

import channel_merge as CM  # noqa: E402

REGISTRY = [
    {'channel_id': 'arryadia', 'channel_ar': 'المغربية الرياضية', 'aliases_ar': []},
    {'channel_id': 'thmanyah1', 'channel_ar': 'ثمانية 1', 'aliases_ar': ['Thmanyah 1']},
]


def row(key, channels, scope='hidden', **extra):
    r = {'match_key': key, 'scope': scope,
         'broadcasts': [{'channel': c, 'channel_id': None} for c in channels]}
    r.update(extra)
    return r


class AFillOnlyPassReachesEveryRow(unittest.TestCase):
    def test_a_hidden_row_gets_the_platform_the_table_names_for_its_channel(self):
        # 2026-12-11: the platform fills ran on `rows` while the file publishes `rows + hidden_rows`, so five
        # hidden rows carried no platform while visible rows naming the same channel carried one.
        doc = {'platform_aliases_exact': {'Thmanyah': ['ثمانية', 'تطبيق ثمانية', 'قنوات ثمانية']}}
        rows = [row('m1', ['قنوات ثمانية'])]
        filled, alias_filled = CM.fill_platforms(rows, doc, {}, {})
        self.assertEqual(alias_filled, 1)
        self.assertEqual(rows[0]['broadcasts'][0]['platform'], 'Thmanyah')

    def test_a_platform_the_tables_do_not_name_stays_null(self):
        doc = {'platform_aliases_exact': {'Thmanyah': ['قنوات ثمانية']}}
        rows = [row('m1', ['المغربية الرياضية'])]
        self.assertEqual(CM.fill_platforms(rows, doc, {}, {}), (0, 0))
        self.assertIsNone(rows[0]['broadcasts'][0].get('platform'),
                          'a platform invented for a name no table holds is a value with nothing behind it')

    def test_a_value_already_there_is_not_rewritten(self):
        doc = {'platform_aliases_exact': {'Thmanyah': ['قنوات ثمانية']}}
        rows = [{'match_key': 'm1', 'scope': 'hidden', 'broadcasts': [
            {'channel': 'قنوات ثمانية', 'platform': 'beIN'}]}]
        CM.fill_platforms(rows, doc, {}, {})
        self.assertEqual(rows[0]['broadcasts'][0]['platform'], 'beIN')

    def test_a_hidden_row_gets_the_id_its_name_already_resolves_to(self):
        rows = [row('m1', ['المغربية الرياضية'])]
        filled = CM.fill_channel_ids_on_every_row(rows, REGISTRY)
        self.assertEqual(filled, 1)
        self.assertEqual(rows[0]['broadcasts'][0]['channel_id'], 'arryadia')
        self.assertIn('registry name', rows[0]['broadcasts'][0]['channel_id_source'])

    def test_a_visible_row_is_filled_by_the_same_rule(self):
        rows = [row('m1', ['Thmanyah 1'], scope=None)]
        self.assertEqual(CM.fill_channel_ids_on_every_row(rows, REGISTRY), 1)
        self.assertEqual(rows[0]['broadcasts'][0]['channel_id'], 'thmanyah1')

    def test_a_null_that_records_its_reason_is_not_a_gap(self):
        rows = [{'match_key': 'm1', 'broadcasts': [
            {'channel': 'المغربية الرياضية', 'channel_id': None,
             'channel_id_state': 'the label names the platform, not this channel'}]}]
        self.assertEqual(CM.fill_channel_ids_on_every_row(rows, REGISTRY), 0)
        self.assertIsNone(rows[0]['broadcasts'][0]['channel_id'])

    def test_a_name_the_registry_does_not_hold_stays_null(self):
        rows = [row('m1', ['قناة مش موجودة'])]
        self.assertEqual(CM.fill_channel_ids_on_every_row(rows, REGISTRY), 0)
        self.assertIsNone(rows[0]['broadcasts'][0]['channel_id'])

    def test_nothing_is_removed_and_no_row_changes_place(self):
        rows = [row('m1', ['المغربية الرياضية']), row('m2', ['قناة مش موجودة']), row('m3', ['ثمانية 1'])]
        before = [(r['match_key'], len(r['broadcasts'])) for r in rows]
        CM.fill_channel_ids_on_every_row(rows, REGISTRY)
        self.assertEqual([(r['match_key'], len(r['broadcasts'])) for r in rows], before,
                         'a fill-only pass may add a value and nothing else')


if __name__ == '__main__':
    unittest.main()
