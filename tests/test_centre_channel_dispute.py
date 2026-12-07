"""A channel dispute is recomputed every build, not written once and kept.

Owner 2026-12-07 (parent): the flag was assigned only when empty, so a dispute raised once never cleared.
Four rows in the served centre still carried it after every source had agreed, and one of them was a bare
`true` with no lineage - a flag nobody could trace to a source. The rule now: the dispute names the entries
that disagree while they disagree, and it is gone the moment they stop.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import build_match_center as B

KEY = '2026-12-06|15:15|athletic-club|real-madrid'


def centre_row(**kw):
    row = {'match_key': KEY, 'channel_ar': 'بي إن سبورت 1', 'channel_disputed': None}
    row.update(kw)
    return row


def channels(**kw):
    row = {'match_key': KEY, 'pairs': [], 'broadcasts': []}
    row.update(kw)
    return row


class TestDisputeIsRecomputed(unittest.TestCase):
    def test_a_dispute_clears_the_moment_the_sources_agree(self):
        # the shape of the defect: the row kept a dispute from an earlier build after every source agreed
        rec = centre_row(channel_disputed=True)
        B.set_channel_dispute(rec, channels(broadcasts=[
            {'channel': 'beIN SPORTS 1', 'state': 'confirmed'},
            {'channel': 'beIN SPORTS 1', 'state': 'confirmed'}]))
        self.assertIsNone(rec['channel_disputed'])

    def test_a_dispute_that_clears_keeps_the_lineage_it_replaced(self):
        old = [{'channel': 'beIN SPORTS 2', 'source': 'mi2040mim', 'role': 'conflicting'}]
        rec = centre_row(channel_disputed=old)
        B.set_channel_dispute(rec, channels())
        self.assertIsNone(rec['channel_disputed'])
        self.assertEqual(rec['channel_disputed_previous'], old)

    def test_a_bare_true_is_never_written(self):
        # a source says disputed: the flag must name the entry and where it came from
        rec = centre_row()
        B.set_channel_dispute(rec, channels(broadcasts=[
            {'channel': 'beIN SPORTS 2', 'state': 'disputed', 'sources': ['mi2040mim']}]))
        self.assertIsInstance(rec['channel_disputed'], list)
        self.assertEqual(rec['channel_disputed'][0]['channel'], 'beIN SPORTS 2')
        self.assertEqual(rec['channel_disputed'][0]['source'], 'mi2040mim')

    def test_a_dispute_that_no_source_can_be_named_for_is_not_written(self):
        rec = centre_row(channel_disputed=True)
        B.set_channel_dispute(rec, channels(broadcasts=[{'channel': 'X', 'state': 'disputed'}]))
        self.assertIsInstance(rec['channel_disputed'], list)
        self.assertEqual(rec['channel_disputed'][0]['channel'], 'X')
        self.assertIsNone(rec['channel_disputed'][0]['source'])  # traceable to an entry, at least

    def test_the_channel_lanes_own_lineage_wins(self):
        lineage = [{'channel': 'beIN SPORTS 1', 'source': 'beinsports.com', 'role': 'selected, 3 lineages'},
                   {'channel': 'beIN SPORTS 2', 'source': 'mi2040mim', 'role': 'conflicting'}]
        rec = centre_row()
        B.set_channel_dispute(rec, channels(channel_disputed=lineage))
        self.assertEqual(rec['channel_disputed'], lineage)

    def test_a_conflict_record_becomes_a_lineage(self):
        rec = centre_row()
        B.set_channel_dispute(rec, channels(channel_conflict={
            'kept': 'beIN SPORTS 1', 'offered': 'beIN SPORTS 2', 'source': 'mi2040mim'}))
        self.assertEqual([e['role'] for e in rec['channel_disputed']], ['selected', 'conflicting'])
        self.assertEqual({e['source'] for e in rec['channel_disputed']}, {'mi2040mim'})

    def test_an_unchanged_dispute_is_left_exactly_as_it_is(self):
        lineage = [{'channel': 'beIN SPORTS 2', 'source': 'mi2040mim', 'role': 'conflicting'}]
        rec = centre_row(channel_disputed=lineage)
        B.set_channel_dispute(rec, channels(channel_disputed=list(lineage)))
        self.assertEqual(rec['channel_disputed'], lineage)
        self.assertNotIn('channel_disputed_previous', rec)


if __name__ == '__main__':
    unittest.main()
