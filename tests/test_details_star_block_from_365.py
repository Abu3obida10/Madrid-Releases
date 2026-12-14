"""The star block a fixture gets when the source that normally carries it did not, and every block names its source.

Measured over the 1,454 served documents at 2026-12-11T11:32Z: 818 carry star rows and 636 carry none. Of those 636,
42 have 365 player_stats or a lineup. So this is a fallback that fills a gap, not a replacement for the block 313
documents could also describe - 313 is how many fixtures 365 has numbers for, 2,452 is how many rows carry an Arabic
name today, and 4,401 is the block as it stands. Three numbers, three questions.

A block that is always full and never says where anything came from is worth less than one that names its source and
sometimes has nothing to show.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_match_details_feed as b  # noqa: E402


class TheBlockIsBuiltFromTheRows365States(unittest.TestCase):
    def test_player_stats_rows_become_the_block_and_the_source_is_named(self):
        d = {'player_stats': {'home': {'rows': [
            {'name_ar': 'أحمد', 'shirt_number': 9, 'position_ar': 'الهجوم', 'goals': 1, 'assists': 0,
             'minutes': 90, 'shots': 3}]}}, 'absent': {}}
        out = b.star_block_from_365(d)
        self.assertEqual(1, out['rows'])
        row = d['players']['home']['stars'][0]
        self.assertEqual('أحمد', row['name_ar'])
        self.assertEqual({'goals': 1, 'assists': 0, 'minutes': 90, 'shots': 3}, row['numbers'])
        self.assertEqual(b.STARS_FROM_365_STATS, d['players']['home']['stars_source'])

    def test_a_fixture_365_has_no_numbers_for_falls_back_to_the_lineup(self):
        d = {'lineups': {'home': {'rows': [{'name_ar': 'أحمد', 'shirt_number': 9,
                                           'photo': 'https://imagecache.365scores.com/x'}]}}, 'absent': {}}
        out = b.star_block_from_365(d)
        self.assertEqual(1, out['rows'])
        self.assertEqual(b.STARS_FROM_365_LINEUP, d['players']['home']['stars_source'])
        self.assertEqual('https://imagecache.365scores.com/x', d['players']['home']['stars'][0]['photo'])

    def test_a_block_that_already_has_rows_is_not_replaced_and_says_where_it_came_from(self):
        d = {'players': {'home': {'stars': [{'name_ar': 'x', 'numbers': {'rating': 8.0}}]}},
             'player_stats': {'home': {'rows': [{'name_ar': 'أحمد', 'goals': 1}]}}, 'absent': {}}
        self.assertEqual(0, b.star_block_from_365(d)['rows'])
        self.assertEqual([{'name_ar': 'x', 'numbers': {'rating': 8.0}}], d['players']['home']['stars'])
        self.assertIn('team block', d['players']['home']['stars_source'])

    def test_a_side_with_nothing_anywhere_says_so_instead_of_going_quiet(self):
        d = {'absent': {}}
        b.star_block_from_365(d)
        self.assertEqual(b.STARS_SOURCE_ABSENT, d['players']['away']['stars_source'])
        self.assertEqual(b.STARS_SOURCE_ABSENT, d['absent']['players.away.stars'])

    def test_the_served_documents_never_lose_a_row_and_every_block_names_a_source(self):
        docs = [os.path.join(ROOT, 'match_details', n) for n in os.listdir(os.path.join(ROOT, 'match_details'))
                if n.endswith('.json') and n != 'index.json']
        self.assertTrue(docs)
        built = 0
        needing = 0
        unnamed_sides = []
        for path in docs:
            with open(path, encoding='utf-8') as f:
                d = json.load(f)
            before = sum(len(((d.get('players') or {}).get(s) or {}).get('stars') or []) for s in ('home', 'away'))
            # 2026-12-14: this asserted `built > 0` over the served documents, and measured 0 on all 1,264 of them
            # because every one already carries its stars block - 1,556 sides populated - so the fallback had no
            # side to fill. The assertion was measuring "the fallback ran" against a corpus that never needs it.
            # What it asserts now is the real invariant: the fallback builds exactly the sides that have no block
            # AND carry 365 numbers, and none of the others.
            for side in ('home', 'away'):
                has = ((d.get('players') or {}).get(side) or {}).get('stars') or []
                stats_rows = (((d.get('player_stats') or {}).get(side) or {}).get('rows') or [])
                lineup_rows = (((d.get('lineups') or {}).get(side) or {}).get('rows') or [])
                named = any((x or {}).get('name_ar') for x in stats_rows + lineup_rows)
                if not has and named:
                    needing += 1
                elif not has and (stats_rows or lineup_rows) and not named:
                    unnamed_sides.append((path, side, d))
            built += b.star_block_from_365(d)['rows']
            # measured 2026-12-14: one side (2026_12_10_13_00_ys_6585_ys_1068865, away) carries 15 stat rows and no
            # Arabic name on any of them. The block is refused on purpose - no Latin on the screen - and the reason
            # left on that side says the rows are there and the names are not, instead of claiming the source
            # published nothing. Checked after the call, because that is what writes the reason.
            for _p, _s, _d in unnamed_sides:
                if _d is d:
                    self.assertEqual((((_d.get('players') or {}).get(_s)) or {}).get('stars_source'),
                                     b.STARS_SOURCE_UNNAMED, _p)
            after = sum(len(((d.get('players') or {}).get(s) or {}).get('stars') or []) for s in ('home', 'away'))
            self.assertGreaterEqual(after, before, path)
            for side in ('home', 'away'):
                self.assertTrue(((d.get('players') or {}).get(side) or {}).get('stars_source'), path)
        self.assertEqual(built, needing, 'the fallback built %d block(s) where %d side(s) have no stars and carry '
                                        '365 numbers' % (built, needing))


if __name__ == '__main__':
    unittest.main()
