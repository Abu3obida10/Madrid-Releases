"""His 34 names resolve to 33 rows in the id map, and the map's own flag is derived, not a second decision.

Two files carry a version of "the competitions he follows": data/competition_alias_table.json holds his 34 names,
and competition_ids_canonical_map.json carries in_his_list on its rows. The second is built from the first
(build_competition_ids_map.py: any(spelling in followed)), so there is one decision and one derivation. This file
holds that arrangement in place: if a followed name ever stops resolving to exactly one row, or the map starts
disagreeing with the table, the two lists can drift apart silently and nobody notices until a screen shows 34 in
one place and 33 in another.
"""
import json
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _table():
    with open(os.path.join(ROOT, 'data', 'competition_alias_table.json'), encoding='utf-8') as f:
        return json.load(f)


def _map():
    with open(os.path.join(ROOT, 'competition_ids_canonical_map.json'), encoding='utf-8') as f:
        return json.load(f)['competitions']


class HisListResolvesToOneMapRow(unittest.TestCase):
    def test_every_followed_name_resolves_to_exactly_one_row(self):
        followed = _table()['followed']
        entries = _map()
        self.assertEqual(len(followed), 34, 'his list is 34 names')
        for name in followed:
            hits = [e for e in entries if name in (e.get('spellings') or []) or e.get('name_ar') == name]
            self.assertEqual(len(hits), 1, '%r resolves to %d map rows' % (name, len(hits)))

    def test_the_34_names_are_33_competitions_and_the_collapse_is_named(self):
        followed = _table()['followed']
        entries = _map()
        hit = {}
        for name in followed:
            for e in entries:
                if name in (e.get('spellings') or []) or e.get('name_ar') == name:
                    hit.setdefault(e['stable_key'], []).append(name)
        self.assertEqual(len(hit), 33, 'his 34 names are 33 competitions, not %d' % len(hit))
        twice = {k: v for k, v in hit.items() if len(v) > 1}
        self.assertEqual(list(twice), ['c365:7808'],
                         'the only competition carrying two of his names is the Egyptian league cup')

    def test_the_map_flag_is_the_same_set_as_his_list(self):
        followed = set(_table()['followed'])
        flagged = {e['stable_key'] for e in _map() if e.get('in_his_list')}
        derived = {e['stable_key'] for e in _map() if any(s in followed for s in (e.get('spellings') or []))}
        self.assertEqual(flagged, derived,
                         'in_his_list is built from the alias table; a row that disagrees is a second decision source')
        self.assertEqual(len(flagged), 33)


if __name__ == '__main__':
    unittest.main()
