#!/usr/bin/env python3
"""A commentator state is a claim about a page; without a page behind it, it is not a state.

Owner 2026-12-09 08:03 Cairo (parent): the served centre carried 108 rows with a `commentator_state` and no
`commentator_provenance`. 86 named no source at all - `fill_channels_from_centre` wrote `not_announced_yet` on every
row it seeded, unconditionally, and a seeded row has read nothing - and 22 named their sources in
`match_channels.pairs[].sources`. The 22 keep the state and get the provenance back; the 86 lose it, because
"nobody read this" must never render as "the source said not yet".
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

import build_match_center as m  # noqa: E402
import fill_channels_from_centre as f  # noqa: E402


class AStateNeedsASource(unittest.TestCase):
    def test_a_state_with_no_source_is_cleared(self):
        rec = {'commentator_state': 'not_announced_yet'}
        m.back_commentator_state(rec, {'pairs': []})
        self.assertIsNone(rec['commentator_state'])

    def test_a_state_with_sources_keeps_its_state_and_gets_provenance(self):
        rec = {'commentator_state': 'not_listed'}
        m.back_commentator_state(rec, {'pairs': [{'sources': ['YSscores', 'd_s29']}]})
        self.assertEqual(rec['commentator_state'], 'not_listed')
        self.assertEqual(rec['commentator_provenance']['source'], 'match_channels_pairs')
        self.assertIn('YSscores', rec['commentator_provenance']['source_label'])

    def test_a_row_with_no_channel_row_at_all_is_cleared(self):
        rec = {'commentator_state': 'no_broadcast_info'}
        m.back_commentator_state(rec, None)
        self.assertIsNone(rec['commentator_state'])

    def test_provenance_that_is_already_there_is_never_overwritten(self):
        rec = {'commentator_state': 'announced',
               'commentator_provenance': {'source': 'match_channels', 'source_label': 'match_channels.json'}}
        m.back_commentator_state(rec, {'pairs': [{'sources': ['YSscores']}]})
        self.assertEqual(rec['commentator_provenance']['source'], 'match_channels')

    def test_a_row_with_no_state_is_left_alone(self):
        rec = {}
        m.back_commentator_state(rec, {'pairs': []})
        self.assertNotIn('commentator_state', rec)


class TheSeededRowWritesNoState(unittest.TestCase):
    def test_the_centre_fill_stub_carries_no_commentator_state(self):
        # the stub is built from a centre row that has no channel row: it read no page, so it states no state
        src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                'scripts', 'fill_channels_from_centre.py'), encoding='utf-8').read()
        self.assertNotIn("'commentator_state': 'not_announced_yet'", src)


if __name__ == '__main__':
    unittest.main()
