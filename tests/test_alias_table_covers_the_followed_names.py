"""Every name on his list that had no row in the alias table now has one.

The table answers one question per centre string: which of his 34 competitions it is, and whether it is shown. A
name on his list with no row falls through to the fold, which is a spelling guess. Nine names were in that state on
2026-12-10; this file holds the rows in place and keeps the counts block honest.

Rows were measured on the published files on 2026-12-10 and are the channel rows for that exact spelling:
دوري روشن السعودي 4, the other eight 0. A zero is recorded as zero - the row says the table was incomplete, not
that a match is missing.

المباريات الودية للأندية and مباراة ودية are deliberately NOT here: both carry their own canonical record and sit in
unresolved, and a row for either one changes what the fold collects. They are a separate decision.
"""
import json
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
COVERED = {
    'دوري ORA': 0,
    'كأس السوبر الإسباني': 0,
    'دوري روشن السعودي': 4,
    'كأس خادم الحرمين الشريفين': 0,
    'كأس مصر': 0,
    'كأس آسيا': 0,
    'دوري الأمم الأوروبية': 0,
    'تصفيات كأس أمم أفريقيا': 0,
    'كأس العالم': 0,
}
DEFERRED = ('المباريات الودية للأندية', 'مباراة ودية')


def _table():
    with open(os.path.join(ROOT, 'data', 'competition_alias_table.json'), encoding='utf-8') as f:
        return json.load(f)


class CoveredNames(unittest.TestCase):
    def test_each_name_is_on_his_list_and_has_exactly_one_row(self):
        t = _table()
        for name in COVERED:
            self.assertIn(name, t['followed'], name)
            rows = [e for e in t['entries'] if e.get('centre_string') == name]
            self.assertEqual(len(rows), 1, 'expected one row for %s, found %d' % (name, len(rows)))

    def test_each_row_says_what_it_is(self):
        t = _table()
        for name, rows_count in COVERED.items():
            row = [e for e in t['entries'] if e.get('centre_string') == name][0]
            self.assertEqual(row['maps_to'], name)
            self.assertEqual(row['rule'], 'on_his_list')
            self.assertEqual(row['render'], 'show')
            self.assertEqual(row['rows'], rows_count, name)

    def test_the_two_friendlies_are_left_for_their_own_decision(self):
        t = _table()
        for name in DEFERRED:
            rows = [e for e in t['entries'] if e.get('centre_string') == name]
            self.assertEqual(rows, [], '%s must not be covered by this patch' % name)


class CountsAgree(unittest.TestCase):
    def test_the_counts_block_matches_the_entries(self):
        t = _table()
        ents, c = t['entries'], t['counts']
        self.assertEqual(c['centre_strings'], len(ents))
        self.assertEqual(c['show'], sum(1 for e in ents if e.get('render') == 'show'))
        self.assertEqual(c['hide'], sum(1 for e in ents if e.get('render') == 'hide'))
        self.assertEqual(c['rows_show'], sum(int(e.get('rows') or 0) for e in ents if e.get('render') == 'show'))
        self.assertEqual(c['rows_hide'], sum(int(e.get('rows') or 0) for e in ents if e.get('render') == 'hide'))

    def test_every_maps_to_is_a_name_on_his_list(self):
        t = _table()
        followed = set(t['followed'])
        for e in t['entries']:
            if e.get('maps_to'):
                self.assertIn(e['maps_to'], followed, e.get('centre_string'))


if __name__ == '__main__':
    unittest.main()
