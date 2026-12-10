"""A carried document loses a `next_match` block whose kickoff has passed, because this build writes it too.

`drop_past_next_match` runs in the write loop, and the write loop visits `docs` - the documents this cycle built. A
row the cycle did not rebuild is written from the file the last build left, so its block never meets the rule.
Measured on the served set at 2026-12-10T08:57:39Z: 51 blocks still named a passed kickoff after the write-loop rule
had run, every one of them inside a `carried_forward` document.

The rule is the same rule; what this file pins is that the carried set reaches it, and that a carried row the cycle
did rebuild is not replaced by its own published copy.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import build_match_details_feed as b  # noqa: E402

NOW = 1796889600.0  # 2026-12-10T08:00:00Z


def team(date):
    return {'name_latin': 'Al Ahly',
            'next_match': {'date': date, 'home': 'A', 'away': 'B'},
            'provenance': {'name_latin': {'read_at_utc': '2026-12-09T21:23:15Z'},
                           'next_match': {'read_at_utc': '2026-12-09T21:23:15Z'}}}


def carried_doc(date):
    return {'match_key': '2026-12-20|18:00|ys:1|ys:2', 'teams': {'home': team(date)}, 'written_at': '2026-12-09T05:00:00Z'}


class ACarriedDocumentReachesTheRule(unittest.TestCase):
    def test_a_passed_block_goes_from_the_carried_document(self):
        docs = {}
        wrote = b.drop_past_next_match_in_carried(['k1'], docs, lambda mk: carried_doc('2026-12-07T19:45:00.000Z'),
                                                  now=NOW)
        self.assertEqual(wrote, ['k1'])
        self.assertIn('k1', docs)
        self.assertNotIn('next_match', docs['k1']['teams']['home'])
        self.assertEqual(docs['k1']['teams']['home']['next_match_absent'], 'kickoff_passed')

    def test_the_carried_document_is_the_one_the_write_loop_writes(self):
        docs = {}
        b.drop_past_next_match_in_carried(['k1'], docs, lambda mk: carried_doc('2026-12-07T19:45:00.000Z'), now=NOW)
        self.assertEqual(docs['k1']['written_at'], '2026-12-09T05:00:00Z')

    def test_a_document_the_cycle_rebuilt_is_not_replaced_by_its_published_copy(self):
        built = carried_doc('2026-12-07T19:45:00.000Z')
        built['fresh'] = True
        docs = {'k1': built}
        wrote = b.drop_past_next_match_in_carried(['k1'], docs, lambda mk: carried_doc('2026-12-07T19:45:00.000Z'),
                                                  now=NOW)
        self.assertEqual(wrote, [])
        self.assertTrue(docs['k1']['fresh'])
        self.assertIn('next_match', docs['k1']['teams']['home'])


class WhatItLeavesAlone(unittest.TestCase):
    def test_a_future_block_is_not_loaded_at_all(self):
        docs = {}
        wrote = b.drop_past_next_match_in_carried(['k1'], docs, lambda mk: carried_doc('2027-02-22T00:00:00.000Z'),
                                                  now=NOW)
        self.assertEqual(wrote, [])
        self.assertEqual(docs, {})

    def test_a_document_that_cannot_be_loaded_is_skipped(self):
        for value in (None, 'not a document', []):
            docs = {}
            wrote = b.drop_past_next_match_in_carried(['k1'], docs, lambda mk, v=value: v, now=NOW)
            self.assertEqual(wrote, [], repr(value))
            self.assertEqual(docs, {})

    def test_a_document_with_no_teams_is_not_rewritten(self):
        docs = {}
        wrote = b.drop_past_next_match_in_carried(['k1'], docs, lambda mk: {'match_key': 'k1'}, now=NOW)
        self.assertEqual(wrote, [])
        self.assertEqual(docs, {})


class ItRunsInMainBeforeTheWriteLoop(unittest.TestCase):
    def test_the_carried_set_is_handed_to_the_rule_before_the_documents_are_written(self):
        with open(os.path.join(ROOT, 'scripts', 'build_match_details_feed.py'), encoding='utf-8') as f:
            source = f.read()
        call = source.index('drop_past_next_match_in_carried(carried, docs, published_doc)')
        self.assertLess(source.index('carried = carry_forward('), call)
        self.assertLess(call, source.index('for mk, doc in docs.items():'))


if __name__ == '__main__':
    unittest.main()
