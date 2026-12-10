#!/usr/bin/env python3
"""The player numbers 365 states for a game, published under the names the source numbers them with.

365 carries per-player numbers for an Egyptian league game (checked on 4804769: 42 stat types on the page), and
none of them is called blocks. The tests below hold three lines: a type is read by its id rather than by the
printed name, a type the source does not state for a player leaves no key on his row (never a zero), and nothing
here is renamed into a stat the source does not publish.
"""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import build_match_details_feed as f  # noqa: E402


def member(mid, name, jersey, position, stats):
    return {'id': mid, 'name': name, 'jerseyNumber': jersey, 'stats': stats}


def game(home_players, away_players):
    """A 365 game response in the shape the endpoint answers with, trimmed to the keys this reader touches."""
    members = []
    sides = {}
    for side, players in (('homeCompetitor', home_players), ('awayCompetitor', away_players)):
        lineup = []
        for mid, name, jersey, position, stats in players:
            members.append({'id': mid, 'name': name, 'jerseyNumber': jersey})
            lineup.append({'id': mid, 'position': {'name': position}, 'stats': stats})
        sides[side] = {'name': 'فريق ' + side, 'lineups': {'members': lineup}}
    return {'game': {'members': members, **sides}, '_read_at_utc': '2026-12-10T00:24:12Z'}


def stat(t, name, value):
    return {'type': t, 'name': name, 'value': value}


HOME = [
    (1, 'عمرو قلاوة', 10, 'وسط', [stat(30, 'الدقائق', "90'"), stat(27, 'الأهداف', '1'), stat(26, 'صناعة', '0'),
                                   stat(19, 'تمريرات صحيحة', '56/67 (84%)'), stat(39, 'تدخلات ناجحة', '3/4 (75%)'),
                                   stat(41, 'اعتراضات', '1'), stat(40, 'تشتيت كرات', '4'),
                                   stat(3, 'إجمالي التسديدات', '2')]),
    (2, 'حارس', 1, 'حارس مرمى', [stat(30, 'الدقائق', "90'"), stat(19, 'تمريرات صحيحة', '14/18 (78%)')]),
    (3, 'بدون أرقام', 7, 'مدافع', []),
]
AWAY = [
    (4, 'عمر طارق', 8, 'وسط', [stat(30, 'الدقائق', "90'"), stat(41, 'اعتراضات', '5'),
                                 stat(39, 'تدخلات ناجحة', '1/2 (50%)')]),
]


class PlayerNumbers(unittest.TestCase):
    def block(self):
        return f.player_match_stats(game(HOME, AWAY), 4804769)

    def row(self, block, side, name):
        return next(r for r in block[side]['rows'] if r['name_ar'] == name)

    def test_a_fraction_keeps_both_numbers(self):
        r = self.row(self.block(), 'home', 'عمرو قلاوة')
        self.assertEqual((r['accurate_passes'], r['passes']), (56, 67))
        self.assertEqual((r['tackles'], r['tackles_attempted']), (3, 4))

    def test_the_count_types_are_read_by_id(self):
        r = self.row(self.block(), 'home', 'عمرو قلاوة')
        self.assertEqual((r['goals'], r['assists'], r['shots'], r['minutes']), (1, 0, 2, 90))
        self.assertEqual((r['interceptions'], r['clearances']), (1, 4))

    def test_a_type_the_source_does_not_state_leaves_no_key(self):
        r = self.row(self.block(), 'home', 'حارس')
        self.assertNotIn('goals', r)
        self.assertNotIn('tackles', r)
        self.assertEqual(r['accurate_passes'], 14)

    def test_a_player_with_no_numbers_is_left_out_rather_than_listed_empty(self):
        names = [r['name_ar'] for r in self.block()['home']['rows']]
        self.assertNotIn('بدون أرقام', names)

    def test_no_field_is_named_blocks(self):
        block = self.block()
        for side in ('home', 'away'):
            for r in block[side]['rows']:
                self.assertNotIn('blocks', r)
                self.assertNotIn('blocked_shots', r)

    def test_the_block_names_its_source_and_the_game(self):
        b = self.block()
        self.assertEqual(b['game_id'], 4804769)
        self.assertIn('4804769', b['source_url'])
        self.assertEqual(b['read_at_utc'], '2026-12-10T00:24:12Z')
        self.assertEqual(b['types']['accurate_passes'], 19)

    def test_the_name_and_shirt_come_from_the_game_members(self):
        r = self.row(self.block(), 'home', 'عمرو قلاوة')
        self.assertEqual(r['shirt_number'], 10)
        self.assertEqual(r['position_ar'], 'وسط')

    def test_a_game_with_no_player_numbers_publishes_nothing(self):
        self.assertIsNone(f.player_match_stats({'game': {'members': []}}, 1))

    def test_the_numbers_are_not_rounded_through_a_string(self):
        r = self.row(self.block(), 'away', 'عمر طارق')
        self.assertEqual(r['interceptions'], 5)
        self.assertEqual(r['tackles'], 1)
        self.assertEqual(r['tackles_attempted'], 2)


if __name__ == '__main__':
    unittest.main()
