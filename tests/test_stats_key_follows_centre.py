"""A stats row takes the centre's key by id pair, and the key map never points at a key no row carries.

Owner 2026-12-09 (parent 07:44). Two defects, both visible on the published files as the same fixture:

  - `match_stats.json` carried `2026-12-10|20:00|ys:101752|ys:101745` while `match_center.json` carried
    `2026-12-10|NA|…` for the same fixture. The name-based join missed it because the centre says الأهلي المصري and
    the stats row says الأهلي, so the stats row kept a kickoff the centre had already refused, and the app - which
    builds its key from the centre - found no row for it.
  - `key_map` held `2026-12-10|18:00|ghazl-el-mahalla|al-ahly-egypt` pointing at a key the file had stopped carrying,
    because a move rewrote the row and only added one mapping instead of following the ones that pointed at it.
"""
import datetime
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


# ==============================================================================================================
# folded in from test_stats_state_settled_from_fields.py (2026-12-10): the row state is read off the row.
# A row's state is read off the row at the end, not inherited from the file it replaces.
#
# 2026-12-10 (owner): two served rows in match_stats.json said `no_fotmob_id` while carrying a `fotmob_match_id`,
# one of them a verified id serving numbers. The state had been copied from the previous build and the fields had moved
# on since. These tests pin the two settlements and, just as important, the boundary: a state that records what a read
# did is not recomputed, because a row's fields cannot reconstruct an event.
# ==============================================================================================================
sys.path.insert(0, os.path.join(ROOT, 'scripts', 'feed_gate'))
import validate_feeds as gate  # noqa: E402

def st_row(key, state, fotmob_id=None, stats=None, kickoff='2026-12-01T16:00:00Z'):
    return {'match_key': key, 'state': state, 'fotmob_match_id': fotmob_id, 'kickoff_utc': kickoff,
            'stats': stats or []}


def st_field(source):
    return {'field': 'goals', 'sources': [{'source': source, 'value': '2'}]}

class TheRowStateIsReadOffTheRow(unittest.TestCase):
    """What a row says about itself is read off the row, at the end, from fields that are final."""

    def test_row_with_an_id_and_numbers_is_not_reported_as_having_no_id(self):
        rows = [st_row('2026-11-29|16:00|ys:101745|ys:101667', 'no_fotmob_id', fotmob_id='1000022864',
                     stats=[st_field('FotMob')])]
        out = S.settle_row_states(rows, {'2026-11-29|16:00|ys:101745|ys:101667'}, quiet=True)
        assert rows[0]['state'] == 'finished', rows[0]['state']
        assert rows[0]['state_was'] == 'no_fotmob_id'
        assert rows[0]['state_since_utc']
        assert out['recomputed'] == 1


    def test_a_row_serving_ys_numbers_alone_reads_ys_only(self):
        rows = [st_row('k1', 'no_fotmob_id', fotmob_id='6050021', stats=[st_field('Yallakora')])]
        S.settle_row_states(rows, {'k1'}, quiet=True)
        assert rows[0]['state'] == 'ys_only', rows[0]['state']


    def test_a_row_with_an_id_and_no_numbers_reads_its_kickoff(self):
        future = (S.NOW_DT + datetime.timedelta(hours=6)).strftime('%Y-%m-%dT%H:%M:%SZ')
        past = (S.NOW_DT - datetime.timedelta(hours=6)).strftime('%Y-%m-%dT%H:%M:%SZ')
        rows = [st_row('ahead', 'no_fotmob_id', fotmob_id='1000022864', kickoff=future),
                st_row('behind', 'no_fotmob_id', fotmob_id='1000022864', kickoff=past)]
        S.settle_row_states(rows, {'ahead', 'behind'}, quiet=True)
        assert rows[0]['state'] == 'not_started', rows[0]['state']
        assert rows[1]['state'] == 'not_read', rows[1]['state']


    def test_a_row_the_centre_dropped_says_so_in_a_state_and_in_arabic(self):
        rows = [st_row('gone', 'no_fotmob_id', fotmob_id=None)]
        out = S.settle_row_states(rows, {'kept'}, quiet=True)
        assert rows[0]['state'] == 'left_centre_coverage'
        assert rows[0]['reason'] == S.LEFT_COVERAGE_REASON_AR
        assert 'خرج من تغطية المركز' in rows[0]['reason']
        assert out['left_coverage'] == 1


    def test_a_row_that_holds_numbers_it_cannot_serve_has_not_left_coverage(self):
        rows = [st_row('gone', 'ys_only', fotmob_id='6028646', stats=[])]
        rows[0]['stats_unverified'] = [st_field('YSscores')]
        out = S.settle_row_states(rows, {'kept'}, quiet=True)
        assert rows[0]['state'] == 'ys_only', rows[0]['state']
        assert 'reason' not in rows[0]
        assert out['left_coverage'] == 0


    def test_a_row_the_centre_dropped_but_that_still_serves_numbers_keeps_its_state(self):
        rows = [st_row('gone', 'finished', fotmob_id='1000022864', stats=[st_field('FotMob')])]
        out = S.settle_row_states(rows, {'kept'}, quiet=True)
        assert rows[0]['state'] == 'finished'
        assert 'reason' not in rows[0]
        assert out['left_coverage'] == 0


    def test_a_state_that_records_what_a_read_did_is_never_recomputed(self):
        rows = [st_row('k1', 'fotmob_unreadable', fotmob_id='1000022864', stats=[]),
                st_row('k2', 'no_stats_on_page', fotmob_id='1000022864', stats=[]),
                st_row('k3', 'id_unverified', fotmob_id='1000022864', stats=[st_field('FotMob')]),
                st_row('k4', 'outside_read_window', fotmob_id='1000022864', stats=[])]
        before = [r['state'] for r in rows]
        out = S.settle_row_states(rows, {'k1', 'k2', 'k3', 'k4'}, quiet=True)
        assert [r['state'] for r in rows] == before
        assert out == {'left_coverage': 0, 'recomputed': 0}


    def test_settling_twice_changes_nothing_the_second_time(self):
        rows = [st_row('gone', 'no_fotmob_id'),
                st_row('hasid', 'no_fotmob_id', fotmob_id='1000022864', stats=[st_field('FotMob')])]
        S.settle_row_states(rows, {'kept'}, quiet=True)
        after_first = [dict(r) for r in rows]
        out = S.settle_row_states(rows, {'kept'}, quiet=True)
        assert [r['state'] for r in rows] == [r['state'] for r in after_first]
        assert out == {'left_coverage': 0, 'recomputed': 0}


    def test_the_gate_knows_the_new_state(self):
        assert 'left_centre_coverage' in gate.MATCH_STATS_ROW_STATES
        # a check in neither set is the gate's own defect, and the counter is a check like any other
        assert 'stats_left_coverage' in gate.REPORTING_CHECKS
