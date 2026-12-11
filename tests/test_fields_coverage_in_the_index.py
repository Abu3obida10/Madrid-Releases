#!/usr/bin/env python3
"""Every block's share of the index, with its denominator, and the lineup block that is not in the documents.

2026-12-11 (parent 18:13): the index carried four states per field and no total, so "what share of the matches has
form" could only be answered by dividing by a number the file does not state. The share is the number a person acts
on - a block that prints empty in 91% of matches is worse than no block - and a share without its denominator is a
number nobody can check.

The lineup is the case the index could not describe at all: it lives in its own tree, one file per fixture, each
naming its match_key, so nothing in the index said what share of matches has one.
"""
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, 'scripts'))

import build_match_details_feed as B  # noqa: E402

INDEX = os.path.join(HERE, 'match_details', 'index.json')


class TheShareAndItsDenominator(unittest.TestCase):
    def test_the_share_is_the_present_count_over_the_total(self):
        got = B.fields_coverage({'form': {'present': 94, 'checked_absent': 5, 'not_probed': 1, 'missing': 0}}, 100)
        self.assertEqual(got['form']['present'], 94)
        self.assertEqual(got['form']['total'], 100)
        self.assertEqual(got['form']['pct'], 94.0)
        self.assertEqual(got['form']['missing'], 0)

    def test_an_empty_index_is_zero_and_not_a_division(self):
        self.assertEqual(B.fields_coverage({'form': {'present': 0}}, 0)['form']['pct'], 0.0)

    def test_a_lineup_file_is_matched_on_the_key_it_carries(self):
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, 'a.json'), 'w', encoding='utf-8') as fh:
                json.dump({'match_key': 'k1'}, fh)
            with open(os.path.join(tmp, 'b.json'), 'w', encoding='utf-8') as fh:
                json.dump({'match_key': 'k9'}, fh)
            got = B.lineups_coverage(['k1', 'k2'], tmp)
            self.assertEqual((got['present'], got['total']), (1, 2))
            self.assertEqual(got['pct'], 50.0)
            self.assertEqual(got['not_probed'], 1, 'a fixture with no lineup file was not read for one')

    def test_the_published_index_states_its_own_denominator(self):
        if not os.path.exists(INDEX):
            self.skipTest('no index')
        doc = json.load(open(INDEX))
        if 'fields_coverage' not in doc:
            self.skipTest('the index has not been rebuilt since fields_coverage was added')
        for field, entry in doc['fields_coverage'].items():
            self.assertEqual(entry['total'], len(doc['matches']), '%s does not state the row count' % field)
            self.assertGreaterEqual(entry['present'], 0)
            self.assertLessEqual(entry['present'], entry['total'])


class TheClaimAndTheDocument(unittest.TestCase):
    """`has` is the row's claim about its own document. Measured 2026-12-11: 304 claims disagreed with the document
    they describe - form 94, table_full 143, players 39, h2h 20, round 8 - and 87 of those said nothing about it
    anywhere. A claim derived once and carried is a claim nobody re-checks."""

    def test_players_is_read_from_the_stars_the_document_actually_carries(self):
        held = {'players': {'home': {'stars': [{'name_latin': 'Zizo'}]}, 'away': {}}}
        self.assertTrue(B.document_has('players', held))
        self.assertFalse(B.document_has('players', {'players': {'home': {}, 'away': {}}}))
        self.assertFalse(B.document_has('players', {'players': {'home': {'stars': []}, 'away': {}}}))

    def test_table_full_is_read_from_the_team_block_and_not_the_top_level(self):
        held = {'teams': {'home': {'table_full': {'position': 1}}, 'away': {}}}
        self.assertTrue(B.document_has('table_full', held))
        self.assertFalse(B.document_has('table_full', {'teams': {'home': {}, 'away': {}}}))
        self.assertFalse(B.document_has('table_full', {'table_full': {'position': 1}}),
                         'the block does not live at the top level, and asking there answered no for 763 rows')

    def test_a_claim_is_counted_in_both_directions(self):
        rows = {'a': {'has': {'form': True}}, 'b': {'has': {'form': False}}}
        docs = {'a': {'form': None}, 'b': {'form': {'home': {'last5': [1]}}}}
        got = B.has_document_mismatches(rows, docs)
        self.assertEqual(got['count'], 2)
        self.assertEqual(got['by_field'], {'form': 2})

    def test_a_row_that_agrees_is_not_counted(self):
        rows = {'a': {'has': {'form': True}}}
        docs = {'a': {'form': {'home': {'last5': [1]}}}}
        self.assertEqual(B.has_document_mismatches(rows, docs)['count'], 0)


if __name__ == '__main__':
    unittest.main()
