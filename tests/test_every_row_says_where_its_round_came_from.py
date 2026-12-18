#!/usr/bin/env python3
"""No row leaves the centre with a round cell and no word for where it came from.

Measured 2026-12-18T20:39:12Z on the served centre (911 rows): round_ar empty on 503, round_source present on 911
and null on all 503 empty rows and on 221 of the 408 filled ones. A present-but-null field reads as a measurement.
"""

import unittest
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_match_center as b


class EveryRowSaysWhereItsRoundCameFrom(unittest.TestCase):
    def test_it(self):
        cases = [
            ({'round_ar': 'الجولة 14', 'round_source': 'live'}, 'live'),
            ({'round_ar': 'الجولة 14', 'round_ar_provenance': {'source': 'ys_match_page'}}, 'ys_match_page'),
            ({'round_ar': 'الجولة 14'}, 'unrecorded'),
            ({'round_ar': None, 'round_ar_absent': b.ROUND_ABSENT_REMOVED}, 'removed_unwitnessed'),
            ({'round_ar': None, 'round_ar_absent': b.LATIN_ONLY}, 'latin_only'),
            ({'round_ar': None, 'round_ar_absent': b.ROUND_PAGE_HAS_NONE}, 'no_data_at_source'),
            ({'round_ar': None, 'ys_match_id': '12345'}, 'not_read'),
            ({'round_ar': None, 'match_key': '2026-12-05|15:00|ys:8493|ys:10262'}, 'not_read'),
            ({'round_ar': None}, 'no_source_id'),
        ]
        for rec, want in cases:
            self.assertEqual(b.settle_round_source(dict(rec)), want, rec)
        allowed = set(b.ROUND_SOURCE_EMPTY) | {'unrecorded'}
        self.assertIn(b.settle_round_source({'round_ar': None, 'round_ar_absent': 'something_new'}), allowed)
