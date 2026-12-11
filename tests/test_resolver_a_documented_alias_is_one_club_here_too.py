#!/usr/bin/env python3
"""A documented alias is the same club in the resolver too, because the comparison lives in one place.

Owner 2026-12-11 (parent): the resolver carried its own club-name score and the copy could not see
`data/club_aliases_365.json`, so a pair the table proves scored 0.38 here and 1.0 in every other lane. Measured on
the five fixtures left unresolved inside the backfill window: every one of them sat in 365's day listing at the
fixture's own kickoff, and the name was the only thing that failed.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import club_alias_365  # noqa: E402
import resolve_365_fixtures as resolver  # noqa: E402

PAIRS = [('قرطاجنة', 'كارتاخينا'), ('جونبوك', 'تشانبوك موتورز'),
         ('كاستيون', 'كاستييون'), ('كولتورال', 'ديبورتيفا ليونيسا')]


class TheResolverReadsTheDocumentedTable(unittest.TestCase):
    def test_a_documented_pair_is_the_same_club_at_the_top_score(self):
        for ours, theirs in PAIRS:
            self.assertEqual(resolver.team_name_sim(ours, theirs), 1.0, (ours, theirs))

    def test_two_clubs_that_share_nothing_stay_far_apart(self):
        self.assertLess(resolver.team_name_sim('قرطاجنة', 'برشلونة'), resolver.NAME_FLOOR)

    def test_the_two_sides_of_one_pair_score_the_same_either_way_round(self):
        for ours, theirs in PAIRS:
            self.assertEqual(resolver.team_name_sim(ours, theirs),
                             resolver.team_name_sim(theirs, ours))


class EveryPairCarriesTheFixtureThatProvesIt(unittest.TestCase):
    def test_the_table_loads_without_refusing_a_pair(self):
        table = club_alias_365.load()
        self.assertEqual([r for r in table['refused']], [])

    def test_each_of_these_pairs_names_a_kickoff_and_a_game(self):
        doc = json.load(open(os.path.join(ROOT, 'data', 'club_aliases_365.json'), encoding='utf-8'))
        seen = {(p.get('ours'), p.get('c365')): p for p in doc.get('pairs') or []}
        for pair in PAIRS:
            entry = seen.get(pair)
            self.assertIsNotNone(entry, pair)
            proof = [e for e in entry.get('evidence') or [] if e.get('kickoff_utc') and e.get('c365_id')]
            self.assertTrue(proof, pair)
            self.assertTrue(entry.get('team_id'), pair)


if __name__ == '__main__':
    unittest.main()
