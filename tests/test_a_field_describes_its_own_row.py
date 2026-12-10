#!/usr/bin/env python3
"""A field that describes a row has to describe the row it is on.

03:43 Cairo (parent): after the channels patch gave seven pairs a registry id, those pairs still
carried `channel_id_state: "not a registry name, alias or key after folding, so no id is claimed"` - the row said it
held no id while it held one. The sentence was written by the layer that first saw the pair and nothing re-read it
when the id arrived, and resolving the pair again could never fix it because the resolver skips an entry that
already holds a valid id.
"""
import importlib.util
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

_spec = importlib.util.spec_from_file_location('resolve_channel_ids', os.path.join(ROOT, 'scripts',
                                                                                   'resolve_channel_ids.py'))
rci = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rci)

STALE = 'not a registry name, alias or key after folding, so no id is claimed'
BY_ID = {'beinsportsxtra5': {'channel_id': 'beinsportsxtra5', 'channel_ar': 'بي إن سبورت إكسترا 5'}}


def pair(**kw):
    p = {'channel': 'beIN Xtra 5', 'channel_id': None, 'channel_id_state': None}
    p.update(kw)
    return p


class APairHoldingAnIdNeverSaysItHoldsNone(unittest.TestCase):
    def test_the_stale_sentence_is_replaced_and_names_the_book_and_the_name(self):
        doc = {'matches': [{'match_key': 'k', 'pairs': [pair(channel_id='beinsportsxtra5', channel_id_state=STALE)]}]}
        self.assertEqual(rci.correct_stale_id_states(doc, BY_ID), 1)
        state = doc['matches'][0]['pairs'][0]['channel_id_state']
        self.assertNotIn('no id is claimed', state)
        self.assertIn('channels_frequencies.json', state, 'the sentence has to name the book the id came from')
        self.assertIn('beIN Xtra 5', state, 'the sentence has to name the name that matched')

    def test_a_pair_with_no_id_keeps_its_reason(self):
        doc = {'matches': [{'match_key': 'k', 'pairs': [pair(channel_id=None, channel_id_state=STALE)]}]}
        self.assertEqual(rci.correct_stale_id_states(doc, BY_ID), 0)
        self.assertEqual(doc['matches'][0]['pairs'][0]['channel_id_state'], STALE)

    def test_a_pair_whose_id_the_book_does_not_know_is_left_alone(self):
        doc = {'matches': [{'match_key': 'k', 'pairs': [pair(channel_id='ghost', channel_id_state=STALE)]}]}
        self.assertEqual(rci.correct_stale_id_states(doc, BY_ID), 0)

    def test_a_correct_sentence_is_not_rewritten(self):
        good = "resolved from channels_frequencies.json: the registry knows this row's channel name 'beIN Xtra 5'"
        doc = {'matches': [{'match_key': 'k', 'pairs': [pair(channel_id='beinsportsxtra5', channel_id_state=good)]}]}
        self.assertEqual(rci.correct_stale_id_states(doc, BY_ID), 0)
        self.assertEqual(doc['matches'][0]['pairs'][0]['channel_id_state'], good)

    def test_broadcasts_are_covered_too(self):
        doc = {'matches': [{'match_key': 'k', 'broadcasts': [pair(channel_id='beinsportsxtra5', channel_id_state=STALE)]}]}
        self.assertEqual(rci.correct_stale_id_states(doc, BY_ID), 1)


if __name__ == '__main__':
    unittest.main()
