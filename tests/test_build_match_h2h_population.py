#!/usr/bin/env python3
"""A fixture whose FotMob page is already proved is in the population, or it never gets read.

Owner 2026-12-08 (parent 16:35): the h2h builder read ids from match_stats.json and lineups/*.json only, so five
fixtures whose id the resolver had proved published no h2h while the page was one fetch away. Only a record the
resolver marked verified or found is an id; a lead is not.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

import build_match_h2h as h  # noqa: E402


class AProvedIdIsInThePopulation(unittest.TestCase):
    def _ids(self, resolver_doc):
        def fake_load(name, default=None):
            if name == 'data/fotmob_match_ids.json':
                return resolver_doc
            if name == 'match_stats.json':
                return {'matches': []}
            return default if default is not None else {}

        real = h.load
        h.load = fake_load
        try:
            return h.fotmob_ids()
        finally:
            h.load = real

    def test_a_verified_id_is_read_from_the_resolver_map(self):
        ids = self._ids({'ids': {'2026-12-06|18:00|ys:7842|ys:7844': {'status': 'verified', 'fotmob_id': 5887693}}})
        self.assertEqual(ids.get('2026-12-06|18:00|ys:7842|ys:7844'), '5887693')

    def test_a_lead_is_not_an_id(self):
        ids = self._ids({'ids': {'2026-12-06|19:00|ys:1|ys:2': {'status': 'unverified', 'fotmob_id': 123},
                                 '2026-12-06|20:00|ys:3|ys:4': {'status': 'found', 'fotmob_id': 456}}})
        self.assertNotIn('2026-12-06|19:00|ys:1|ys:2', ids)
        self.assertEqual(ids.get('2026-12-06|20:00|ys:3|ys:4'), '456')
