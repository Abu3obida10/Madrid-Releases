import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
from player_crosswalk import match_name, squad_name_map, crosswalk  # noqa: E402
import unittest

BLOCK = {'players': [
    {'name_latin': 'Abdullah Al Hamdan', 'player_id': 111},
    {'name_latin': 'Mohamed Salah', 'player_id': 222},
    {'name_latin': 'Mohamed Salah', 'player_id': 333},   # two men, one name, one squad
    {'name_latin': 'Saud Abdulhamid', 'player_id': 444},
]}




class OneSquadOneExactName(unittest.TestCase):
    def test_exact_match_is_accepted(self):
        m = squad_name_map(BLOCK)
        assert match_name('Abdullah Al Hamdan', m) == (111, None)


    def test_duplicate_name_fails_and_does_not_pick_the_first(self):
        m = squad_name_map(BLOCK)
        pid, reason = match_name('Mohamed Salah', m)
        assert pid is None
        assert reason == 'duplicate_name_in_squad'


    def test_no_normalisation(self):
        m = squad_name_map(BLOCK)
        for variant in ('abdullah al hamdan', 'Abdullah  Al Hamdan', 'Abdullah Al-Hamdan', 'A. Al Hamdan'):
            pid, reason = match_name(variant, m)
            assert pid is None, variant
            assert reason == 'no_exact_name_in_squad', variant


    def test_unknown_name_is_unmatched_with_reason(self):
        m = squad_name_map(BLOCK)
        assert match_name('Someone Else', m) == (None, 'no_exact_name_in_squad')


    def test_no_club_block_matches_nothing(self):
        shard = {'home': {'starters': [{'name_latin': 'Abdullah Al Hamdan'}], 'bench': []},
                 'away': {'starters': [], 'bench': []}}
        out = crosswalk(shard, None)
        assert out[('home', 'Abdullah Al Hamdan')] == (None, 'no_club_block')


    def test_crosswalk_uses_one_squad_only(self):
        shard = {'home': {'starters': [{'name_latin': 'Saud Abdulhamid'}], 'bench': []},
                 'away': {'starters': [{'name_latin': 'Abdullah Al Hamdan'}], 'bench': []}}
        out = crosswalk(shard, BLOCK)
        # both names exist in the one block handed in, so both resolve; the point is that the
        # function never reaches for another club's squad to complete a side
        assert out[('home', 'Saud Abdulhamid')] == (444, None)
        assert out[('away', 'Abdullah Al Hamdan')] == (111, None)


if __name__ == '__main__':
    unittest.main()
