#!/usr/bin/env python3
"""An id doubt is cleared by a page read, never by a corrected citation.

Owner 2026-12-08 (parent 07:56): a pass in this builder promoted `id_unverified` to `verified` whenever every fotmob
citation in the block named one id. The doubt says "these numbers may belong to another match"; a rewritten url says
nothing about the numbers. rebuild_citations rewrites the citation, so the pass always found one id and always cleared
the doubt - four blocks read from another match's page came out `verified` that way. These tests fail if the promotion
comes back.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, 'scripts'))

import build_match_details_feed as b  # noqa: E402

SRC = open(os.path.join(HERE, 'scripts', 'build_match_details_feed.py'), encoding='utf-8').read()


class NoPromotionWithoutARead(unittest.TestCase):
    def test_nothing_promotes_an_unverified_row_to_verified(self):
        for bad in ("r['state'] = 'verified'", '_r[\'state\'] = \'verified\''):
            self.assertNotIn(bad, SRC, 'a row state is being promoted without a page read: %s' % bad)

    def test_the_unread_reverification_record_is_gone(self):
        # it recorded a correction and no reader ever saw it; the comment above the removed pass may still name it
        code = [ln for ln in SRC.splitlines() if not ln.lstrip().startswith('#')]
        self.assertFalse([ln for ln in code if 'reverified_after_id_correction' in ln])

    def test_the_function_that_cleared_the_doubt_is_gone(self):
        self.assertFalse(hasattr(b, 'reverify_corrected_block'))

    def test_the_stats_lane_is_where_verified_is_earned(self):
        # the state comes from the stats file, written by the lane that reads the page
        st = {'stats': [{'key': 'possession', 'label_ar': 'الاستحواذ', 'status': 'verified',
                         'home': 58, 'away': 42,
                         'sources': [{'source': 'FotMob', 'url': 'https://www.fotmob.com/match/6050105',
                                      'read_at_utc': '2026-12-08T07:55:00Z', 'home': 58, 'away': 42}]}]}
        block = b.stats_block(st)
        self.assertEqual(block['rows'][0]['state'], 'verified')
