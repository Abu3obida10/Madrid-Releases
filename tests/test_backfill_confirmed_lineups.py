#!/usr/bin/env python3
"""A started match gets the sheet its shard already holds, with a name a reader may show.

21 of the 22 fixtures that kicked off in the 24 hours before 2026-12-09T23:39Z
had no row in `expected_lineups.json` while every one of them held 11+11 confirmed starters in `lineups/<key>.json`.
These tests pin the three things that decide whether the repair is honest: it never overwrites a row that has an XI,
it keeps the shard's own read time instead of the clock of the repair, and it never publishes a generated Arabic name
- a transliteration is shown as the Latin original, and the side says which script it is in.
"""
import datetime as dt
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import backfill_confirmed_lineups as bf  # noqa: E402

NOW = dt.datetime(2026, 12, 9, 23, 39, tzinfo=dt.timezone.utc)
READ_AT = '2026-12-09T19:05:28Z'


def player(i, pos_id, name_ar, name_latin, src, x=None, y=None):
    return {'player_id': 1000 + i, 'shirt_number': str(i + 1), 'position_id': pos_id,
            'x': x, 'y': y, 'name_latin': name_latin, 'name_ar': name_ar, 'name_ar_source': src}


def eleven(pos_id=32, src='curated', prefix='لاعب', latin='Player', measured=True):
    out = []
    for i in range(11):
        x = 0.1 + (i % 4) * 0.2 if measured else None
        y = 0.1 + (i // 4) * 0.2 if measured else None
        out.append(player(i, 11 if i == 0 else pos_id, '%s %d' % (prefix, i), '%s %d' % (latin, i), src, x, y))
    return out


def shard(lineup_type='standard', home=None, away=None):
    return {'schema': 'match-lineup/1', 'lineup_type': lineup_type, 'read_at_utc': READ_AT,
            'source_url': 'https://www.ysscores.com/ar/match/12345/x',
            'home': {'team_id': 1, 'formation': '4-3-3', 'starters': home if home is not None else eleven(),
                     'bench': []},
            'away': {'team_id': 2, 'formation': '4-3-3', 'starters': away if away is not None else eleven(),
                     'bench': []}}


CENTRE = {'matches': [
    {'match_key': '2026-12-09|20:00|ys:1|ys:2', 'kickoff_utc': '2026-12-09T20:00:00Z',
     'competition_ar': 'ليغا', 'home_ar': 'الأول', 'away_ar': 'التاني'},
    {'match_key': '2026-12-10|20:00|ys:3|ys:4', 'kickoff_utc': '2026-12-10T20:00:00Z',
     'competition_ar': 'ليغا', 'home_ar': 'التالت', 'away_ar': 'الرابع'},
]}


class Backfill(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.addCleanup(lambda: __import__('shutil').rmtree(self.dir, ignore_errors=True))
        self.lineups = os.path.join(self.dir, 'lineups')
        os.makedirs(self.lineups)

    def put(self, key, doc):
        path = bf.shard_path(self.lineups, key)
        with open(path, 'w', encoding='utf-8') as fh:
            json.dump(doc, fh, ensure_ascii=False)
        return path

    def run_backfill(self, doc=None):
        doc = doc or {'fixtures': []}
        rows, skipped = bf.backfill(CENTRE, doc, self.lineups, NOW)
        bf.bx.attach_lines(rows)
        return rows, skipped

    def test_a_started_fixture_with_no_row_gets_the_shards_sheet(self):
        self.put('2026-12-09|20:00|ys:1|ys:2', shard())
        rows, skipped = self.run_backfill()
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row['state'], 'confirmed')
        self.assertEqual(row['checked_at'], READ_AT)
        self.assertEqual(len(row['home']['starters']), 11)
        self.assertEqual(row['status_by_side'], {'home': 'confirmed', 'away': 'confirmed'})
        self.assertEqual(row['lineup_source'], 'fotmob')

    def test_the_read_time_is_the_shards_and_not_the_repairs_clock(self):
        self.put('2026-12-09|20:00|ys:1|ys:2', shard())
        rows, _ = self.run_backfill()
        self.assertNotEqual(rows[0]['checked_at'], NOW.isoformat())
        self.assertEqual(rows[0]['read_mode'], 'shard')

    def test_a_row_that_already_has_an_xi_is_never_touched(self):
        self.put('2026-12-09|20:00|ys:1|ys:2', shard())
        doc = {'fixtures': [{'match_key': '2026-12-09|20:00|ys:1|ys:2', 'state': 'both',
                             'home': {'starters': [{'name_ar': 'x'}]}}]}
        rows, _ = self.run_backfill(doc)
        self.assertEqual(rows, [])

    def test_a_fixture_that_has_not_kicked_off_is_not_this_writers_business(self):
        self.put('2026-12-10|20:00|ys:3|ys:4', shard())
        rows, _ = self.run_backfill()
        self.assertEqual(rows, [])

    def test_a_predicted_shard_is_not_an_announced_sheet(self):
        self.put('2026-12-09|20:00|ys:1|ys:2', shard(lineup_type='predicted'))
        rows, skipped = self.run_backfill()
        self.assertEqual(rows, [])
        self.assertEqual(skipped[0][1], 'shard is predicted, not an announced sheet')

    def test_a_shard_with_ten_starters_is_refused_with_its_reason(self):
        self.put('2026-12-09|20:00|ys:1|ys:2', shard(home=eleven()[:10]))
        rows, skipped = self.run_backfill()
        self.assertEqual(rows, [])
        self.assertIn('eleven starters', skipped[0][1])

    def test_a_generated_arabic_name_is_published_as_its_latin_original(self):
        self.put('2026-12-09|20:00|ys:1|ys:2',
                 shard(home=eleven(src='generated', prefix='مولّد', latin='Hugo')))
        rows, _ = self.run_backfill()
        first = rows[0]['home']['starters'][0]
        self.assertIsNone(first['name_ar'])
        self.assertEqual(first['name_ar_source'], 'missing')
        self.assertEqual(first['name_latin'], 'Hugo 0')
        self.assertEqual(rows[0]['home']['name_script'], 'latin')

    def test_a_curated_arabic_name_is_kept_and_labelled(self):
        self.put('2026-12-09|20:00|ys:1|ys:2', shard())
        rows, _ = self.run_backfill()
        first = rows[0]['home']['starters'][0]
        self.assertEqual(first['name_ar_source'], 'curated')
        self.assertIn('لاعب', first['name_ar'])
        self.assertEqual(rows[0]['home']['name_script'], 'ar')

    def test_the_keeper_is_first_even_when_the_source_lists_him_last(self):
        starters = eleven()[1:] + [eleven()[0]]
        self.put('2026-12-09|20:00|ys:1|ys:2', shard(home=starters))
        rows, _ = self.run_backfill()
        self.assertEqual(rows[0]['home']['starters'][0]['position'], 'GK')

    def test_no_positions_means_no_line_and_no_rows(self):
        self.put('2026-12-09|20:00|ys:1|ys:2', shard(home=eleven(measured=False), away=eleven(measured=False)))
        rows, _ = self.run_backfill()
        self.assertTrue(all(p['line'] is None for p in rows[0]['home']['starters']))

    def test_position_bands_follow_the_sources_own_ids(self):
        self.assertEqual(bf.position_of({'position_id': 11}), 'GK')
        self.assertEqual(bf.position_of({'position_id': 32}), 'DF')
        self.assertEqual(bf.position_of({'position_id': 64}), 'MF')
        self.assertEqual(bf.position_of({'position_id': 103}), 'FW')
        self.assertEqual(bf.position_of({'position_id': 2}), 'DF')
        self.assertIsNone(bf.position_of({'position_id': None}))

    def test_the_counts_are_recomputed_for_the_rows_this_writer_adds(self):
        self.put('2026-12-09|20:00|ys:1|ys:2', shard())
        doc = {'fixtures': [], 'counts': {'fixtures': 0, 'both_sides': 0, 'none': 0}}
        rows, _ = self.run_backfill(doc)
        doc['fixtures'] = rows
        counts = bf.recompute_counts(doc)
        self.assertEqual(counts['fixtures'], 1)
        self.assertEqual(counts['sides_confirmed'], 2)
        self.assertIn('ليغا', counts['competitions'])


if __name__ == '__main__':
    unittest.main()
