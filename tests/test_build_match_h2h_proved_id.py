#!/usr/bin/env python3
"""A proved FotMob id outranks a row that names a team id, and a team id is never asked for.

Owner 2026-12-08 (parent 16:37): match_stats.json carried 608449 in `fotmob_match_id` for a fixture whose
home team id is 608449, and that row outranked the proved map, so the page was asked for at /match/608449
and answered 404 while the resolver's proved 5996775 sat unread.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

import build_match_h2h as h  # noqa: E402


class AProvedIdBeatsARowThatNamesATeamId(unittest.TestCase):
    """Owner 2026-12-08 (parent 16:37): match_stats.json carried 608449 in `fotmob_match_id` for a fixture whose
    home team id is 608449, and that row outranked the proved map, so the page was asked for at /match/608449 and
    answered 404. The proved id wins, and an id that is one of the fixture's own team ids is never used.
    """

    def test_the_proved_id_wins_over_the_stats_row(self):
        mk = '2026-12-08|18:00|ys:608449|ys:101757'

        def fake_load(name, default=None):
            if name == 'data/fotmob_match_ids.json':
                return {'ids': {mk: {'status': 'verified', 'fotmob_id': 5996775}}}
            if name == 'match_stats.json':
                return {'matches': [{'match_key': mk, 'fotmob_match_id': 608449}]}
            return default if default is not None else {}

        real = h.load
        h.load = fake_load
        try:
            ids = h.fotmob_ids([{'match_key': mk, 'home_team_id': 608449, 'away_team_id': 101757}])
        finally:
            h.load = real
        self.assertEqual(ids.get(mk), '5996775')

    def test_an_id_that_is_the_fixture_own_team_id_is_not_an_id(self):
        mk = '2026-12-08|11:00|ys:101646|ys:1034621'

        def fake_load(name, default=None):
            if name == 'data/fotmob_match_ids.json':
                return {'ids': {}}
            if name == 'match_stats.json':
                return {'matches': [{'match_key': mk, 'fotmob_match_id': 101646}]}
            return default if default is not None else {}

        real = h.load
        h.load = fake_load
        try:
            ids = h.fotmob_ids([{'match_key': mk, 'home_team_id': 101646, 'away_team_id': 1034621}])
        finally:
            h.load = real
        self.assertNotIn(mk, ids)
