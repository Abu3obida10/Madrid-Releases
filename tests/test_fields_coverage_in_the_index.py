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


if __name__ == '__main__':
    unittest.main()
