"""A stats row takes the centre's key by id pair, and the key map never points at a key no row carries.

Owner 2026-12-09 (parent 07:44). Two defects, both visible on the published files as the same fixture:

  - `match_stats.json` carried `2026-12-10|20:00|ys:101752|ys:101745` while `match_center.json` carried
    `2026-12-10|NA|…` for the same fixture. The name-based join missed it because the centre says الأهلي المصري and
    the stats row says الأهلي, so the stats row kept a kickoff the centre had already refused, and the app - which
    builds its key from the centre - found no row for it.
  - `key_map` held `2026-12-10|18:00|ghazl-el-mahalla|al-ahly-egypt` pointing at a key the file had stopped carrying,
    because a move rewrote the row and only added one mapping instead of following the ones that pointed at it.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import apply_match_channels_patch as A  # noqa: E402
import build_match_stats as S  # noqa: E402

STATS_KEY = '2026-12-10|20:00|ys:101752|ys:101745'
CENTRE_KEY = '2026-12-10|NA|ys:101752|ys:101745'


def stats_row(key=STATS_KEY):
    return {'match_key': key, 'kickoff_utc': '2026-12-10T20:00:00Z', 'home_name_ar': 'غزل المحلة',
            'away_name_ar': 'الأهلي', 'state': 'not_started'}


def centre_row(key=CENTRE_KEY, ko=None):
    return {'match_key': key, 'kickoff_utc': ko, 'date': '2026-12-10', 'home_ar': 'غزل المحلة',
            'away_ar': 'الأهلي المصري'}


class TheKeyComesFromTheCentre(unittest.TestCase):
    def test_a_name_that_differs_does_not_keep_a_kickoff_the_centre_withdrew(self):
        kept = {STATS_KEY: stats_row()}
        out = S.rekey_to_centre_by_ids(kept, [centre_row()])
        self.assertEqual(list(kept), [CENTRE_KEY])
        row = kept[CENTRE_KEY]
        self.assertIsNone(row['kickoff_utc'], 'the centre publishes no time, so neither does the stats row')
        self.assertEqual(row['date'], '2026-12-10')
        self.assertEqual(row['rekeyed_from'], [STATS_KEY])
        self.assertEqual(out['moved'], 1)

    def test_a_row_already_on_the_centre_key_keeps_its_place(self):
        kept = {CENTRE_KEY: {'match_key': CENTRE_KEY, 'kickoff_utc': None, 'date': '2026-12-10'}}
        out = S.rekey_to_centre_by_ids(kept, [centre_row()])
        self.assertEqual(list(kept), [CENTRE_KEY])
        self.assertEqual(out, {'moved': 0, 'kickoff_from_centre': 0, 'date_from_centre': 0, 'dropped': 0,
                                'unkeyable': 0, 'unkeyable_keys': []})

    def test_two_rows_for_one_fixture_leave_one(self):
        kept = {STATS_KEY: stats_row(), CENTRE_KEY: {'match_key': CENTRE_KEY, 'kickoff_utc': None}}
        out = S.rekey_to_centre_by_ids(kept, [centre_row()])
        self.assertEqual(list(kept), [CENTRE_KEY])
        self.assertEqual(out['dropped'], 1)

    def test_a_fixture_with_no_centre_row_is_left_alone(self):
        kept = {STATS_KEY: stats_row()}
        S.rekey_to_centre_by_ids(kept, [centre_row('2026-12-10|NA|ys:1|ys:2')])
        self.assertEqual(list(kept), [STATS_KEY])


class TheKeyMapFollowsTheMove(unittest.TestCase):
    def test_every_mapping_that_pointed_at_the_old_key_follows_it(self):
        old = '2026-12-10|18:00|ys:101752|ys:101745'
        new = '2026-12-10|20:00|ys:101752|ys:101745'
        stats = {'matches': [{'match_key': old, 'kickoff_utc': '2026-12-10T18:00:00Z'}],
                 'key_map': {'2026-12-10|18:00|ghazl-el-mahalla|al-ahly-egypt': old}}
        patch = {'corrections': [{'retired_key': old, 'new_key': new,
                                  'row': {'match_key': new, 'kickoff_utc': '2026-12-10T20:00:00Z',
                                          'kickoff_policy': 'replaced_by_newer_read'}}]}
        before = len(stats['matches'])
        A.apply_stats(stats, patch)
        live = {m['match_key'] for m in stats['matches']}
        self.assertEqual(live, {new})
        self.assertEqual(len(stats['matches']), before, 'a correction moves a row, it never adds one')
        dead = {k: v for k, v in stats['key_map'].items() if v not in live}
        self.assertEqual(dead, {}, 'a mapping must not point at a key no row carries')
        self.assertEqual(stats['key_map']['2026-12-10|18:00|ghazl-el-mahalla|al-ahly-egypt'], new)


if __name__ == '__main__':
    unittest.main()
