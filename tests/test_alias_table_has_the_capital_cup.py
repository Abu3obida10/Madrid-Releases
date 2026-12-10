"""كأس عاصمة مصر is on his list and had no row in the alias table.

The table answers one question per centre string: which of his 34 competitions it is, and whether it is shown. A
string on his list with no entry falls through to the fold, which is a spelling guess - the same mechanism that let
a name carry a competition it does not belong to. The entry records the decision where the table keeps decisions.

Measured 2026-12-10 on the published files: 0 rows in match_center.json, match_channels.json and match_stats.json
carry this competition, so the entry changes no output today. It changes the record: competition_canonical.json
already carries c365:7808 for it, and the two files now say the same thing.
"""
import json
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NAME = 'كأس عاصمة مصر'


def _table():
    with open(os.path.join(ROOT, 'data', 'competition_alias_table.json'), encoding='utf-8') as f:
        return json.load(f)


def _canonical():
    with open(os.path.join(ROOT, 'data', 'competition_canonical.json'), encoding='utf-8') as f:
        return json.load(f)


class CapitalCupEntry(unittest.TestCase):
    def test_it_is_on_his_list(self):
        self.assertIn(NAME, _table()['followed'])

    def test_the_table_carries_a_row_for_it(self):
        rows = [e for e in _table()['entries'] if e.get('centre_string') == NAME]
        self.assertEqual(len(rows), 1, 'expected exactly one entry for %s' % NAME)

    def test_the_row_says_what_it_is(self):
        row = [e for e in _table()['entries'] if e.get('centre_string') == NAME][0]
        self.assertEqual(row['maps_to'], NAME)
        self.assertEqual(row['rule'], 'on_his_list')
        self.assertEqual(row['render'], 'show')
        self.assertEqual(row['rows'], 0)

    def test_the_two_files_agree_on_the_identity(self):
        # the canonical file is where an id lives; the alias table is where the screen decision lives. A row that
        # maps to a name the canonical file does not carry would be a second, disagreeing record.
        canon = _canonical()
        ids = {}
        for rec in canon['competitions']:
            for name in [rec.get('name_ar')] + list(rec.get('aliases') or []):
                if name:
                    ids[name] = rec['id']
        row = [e for e in _table()['entries'] if e.get('centre_string') == NAME][0]
        self.assertEqual(ids.get(row['maps_to']), 'c365:7808')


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
