#!/usr/bin/env python3
"""The SofaScore pass reaches the published expected_lineups.json, under the rules the lane already ran by.

Owner 2026-12-09 13:41 Cairo (parent): 365 first; two eleven that disagree are a conflict written on the row, never a
pick; a side needs a full eleven; a stale payload is not used; "asked and nothing" and "not asked" read differently.
"""
import datetime as dt
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

import sofascore_overlay as so  # noqa: E402

NOW = dt.datetime(2026, 12, 9, 12, 0, tzinfo=dt.timezone.utc)
READ = '2026-12-09T11:30:00+00:00'
NAMES = ['Adams', 'Brown', 'Clark', 'Davis', 'Evans', 'Foster', 'Green', 'Hughes', 'Irwin', 'Jones', 'Keane']


def ss_players(names=NAMES):
    return [{'id': 100 + i, 'name': n, 'ar': None, 'num': str(i + 1), 'pos': 'G' if i == 0 else 'M'}
            for i, n in enumerate(names)]


def ss_row(k='k1', home=None, away=None, ev=7, ls=200, confirmed=False):
    return {'k': k, 'ev': ev, 'ls': ls, 'confirmed': confirmed,
            'home': {'formation': '4-4-2', 'players': home if home is not None else ss_players()},
            'away': {'formation': '4-3-3', 'players': away if away is not None else ss_players()}}


def payload(*rows, read_at=READ):
    return {'read_at': read_at, 'rows': list(rows)}


def fx(key='k1', state='none', home=None, away=None):
    return {'match_key': key, 'state': state, 'home_name_ar': 'أ', 'away_name_ar': 'ب', 'home': home, 'away': away,
            'reason_ar': 'x', 'checked_at': '2026-12-09T10:00:00+00:00', 'xi_state': {'home': 'not_published',
                                                                                    'away': 'not_published'}}


def side365(names=NAMES):
    return {'source': '365scores', 'formation': '4-4-2',
            'starters': [{'name_latin': n, 'position': 'MF'} for n in names]}


class Adds(unittest.TestCase):
    def test_a_missing_side_with_a_full_eleven_is_added_and_the_row_follows(self):
        f = fx()
        out = so.apply([f], payload(ss_row()), 'applied', 1800)
        self.assertEqual(f['state'], 'both')
        self.assertEqual(f['source'], 'sofascore')
        self.assertEqual(f['checked_at'], READ)
        self.assertTrue(f['source_has_lineups'])
        self.assertNotIn('reason_ar', f)
        self.assertEqual(f['xi_state'], {'home': 'parsed', 'away': 'parsed'})
        self.assertEqual(f['home']['source'], 'sofascore')
        self.assertEqual(len(f['home']['starters']), 11)
        self.assertEqual(f['home']['starters'][0]['player_id'], 'ss:100')
        self.assertEqual(f['home']['starters'][0]['player_id_source'], 'sofascore')
        self.assertIsNone(f['home']['starters'][0]['x'])
        self.assertEqual((out['sides_added'], out['fixtures_added']), (2, 1))

    def test_a_partial_list_is_recorded_and_never_drawn(self):
        f = fx()
        out = so.apply([f], payload(ss_row(home=ss_players()[:10])), 'applied', 10)
        self.assertIsNone(f['home'])
        self.assertEqual(f['ss_partial'], {'home': 10})
        self.assertEqual(f['state'], 'one_side')
        self.assertEqual(out['partial_sides'], 1)

    def test_the_confirmed_flag_is_the_sources_own(self):
        f = fx()
        so.apply([f], payload(ss_row(confirmed=True)), 'applied', 10)
        self.assertEqual(f['home']['status'], 'confirmed')


class ThreeSixtyFiveFirst(unittest.TestCase):
    def test_a_side_365_published_is_never_touched(self):
        mine = side365()
        f = fx(state='one_side', home=mine)
        so.apply([f], payload(ss_row()), 'applied', 10)
        self.assertIs(f['home'], mine)
        self.assertEqual(f['home']['source'], '365scores')
        self.assertEqual(f['away']['source'], 'sofascore')
        self.assertEqual(f['source'], 'mixed')

    def test_two_agreeing_elevens_leave_a_check_and_no_conflict(self):
        f = fx(state='both', home=side365(), away=side365())
        out = so.apply([f], payload(ss_row()), 'applied', 10)
        self.assertEqual(f['ss_check']['home']['agree'], 11)
        self.assertNotIn('ss_conflict', f)
        self.assertEqual((out['compared'], out['conflicts']), (1, 0))

    def test_two_elevens_that_disagree_are_a_conflict_and_365_stays(self):
        other = ['Xavier', 'Yilmaz', 'Zidane', 'Quinn', 'Rossi', 'Silva', 'Tanaka', 'Umar', 'Vega', 'Jones', 'Keane']
        mine = side365()
        f = fx(state='both', home=mine, away=side365())
        out = so.apply([f], payload(ss_row(home=ss_players(other))), 'applied', 10)
        self.assertTrue(f['ss_conflict'])
        self.assertEqual(f['ss_check']['home']['agree'], 2)
        self.assertIn('Adams', f['ss_check']['home']['only_365'])
        self.assertIn('Xavier', f['ss_check']['home']['only_sofascore'])
        self.assertIs(f['home'], mine)
        self.assertEqual(f['home']['source'], '365scores')
        self.assertEqual(out['conflicts'], 1)

    def test_nine_of_eleven_is_the_line(self):
        nine = NAMES[:9] + ['Xavier', 'Yilmaz']
        f = fx(state='both', home=side365(), away=side365())
        so.apply([f], payload(ss_row(home=ss_players(nine))), 'applied', 10)
        self.assertNotIn('ss_conflict', f)
        eight = NAMES[:8] + ['Xavier', 'Yilmaz', 'Zidane']
        g = fx(state='both', home=side365(), away=side365())
        so.apply([g], payload(ss_row(home=ss_players(eight))), 'applied', 10)
        self.assertTrue(g['ss_conflict'])


class WhatTheRowSays(unittest.TestCase):
    def state_of(self, row):
        f = fx()
        so.apply([f], payload(row), 'applied', 10)
        return f['ss_state']

    def test_the_four_states(self):
        self.assertEqual(self.state_of(ss_row()), 'xi_available')
        self.assertEqual(self.state_of(ss_row(home=[], away=[], ls=404)), 'none_in_source')
        self.assertEqual(self.state_of(ss_row(home=[], away=[], ls=200)), 'none_in_source')
        self.assertEqual(self.state_of(ss_row(home=[], away=[], ls=None)), 'unreachable')
        self.assertEqual(self.state_of(ss_row(home=[], away=[], ls=500)), 'unreachable')
        self.assertEqual(self.state_of(dict(ss_row(home=[], away=[]), ev=None)), 'not_in_source')

    def test_a_search_that_never_answered_is_unreachable_not_absent(self):
        """A 403 leaves no `ev`, so without this the published row says the source does not carry the fixture.
        `unreachable` is the only word for "we could not ask", and it has to win over "not in the source"."""
        self.assertEqual(self.state_of(dict(ss_row(home=[], away=[]), ev=None,
                                            searched={'h': False, 'a': True})), 'unreachable')
        self.assertEqual(self.state_of(dict(ss_row(home=[], away=[]), ev=None,
                                            state_h='unreachable', state_a='unreachable')), 'unreachable')
        # the payload's word before the rename
        self.assertEqual(self.state_of(dict(ss_row(home=[], away=[]), ev=None,
                                            state_h='could_not_ask', state_a='could_not_ask')), 'unreachable')
        # both sides answered and there is no fixture: still absent, not unreachable
        self.assertEqual(self.state_of(dict(ss_row(home=[], away=[]), ev=None,
                                            searched={'h': True, 'a': True})), 'not_in_source')

    def test_a_row_the_payload_does_not_mention_is_left_alone(self):
        f = fx(key='other')
        so.apply([f], payload(ss_row()), 'applied', 10)
        self.assertNotIn('ss_state', f)
        self.assertEqual(f['state'], 'none')

    def test_a_not_mapped_row_is_left_alone(self):
        f = fx(state='not_mapped')
        so.apply([f], payload(ss_row()), 'applied', 10)
        self.assertEqual(f['state'], 'not_mapped')
        self.assertNotIn('ss_state', f)

    def test_the_oldest_sighting_is_kept(self):
        f = fx()
        so.apply([f], payload(ss_row()), 'applied', 10, {('k1', 'home'): '2026-12-09T06:00:00+00:00'})
        self.assertEqual(f['home']['first_seen_ever_utc'], '2026-12-09T06:00:00+00:00')
        self.assertEqual(f['home']['first_seen_utc'], READ)
        self.assertEqual(f['away']['first_seen_ever_utc'], READ)
        self.assertEqual(f['first_seen_ever']['home'], '2026-12-09T06:00:00+00:00')


class ThePayloadItself(unittest.TestCase):
    def write(self, obj):
        # a fixture the test makes is a fixture the test removes. This helper is called
        # once per assertion and left a directory behind each time, which is how the suite's temp-dir count drifted
        # past the ceiling scripts/known_temp_dirs.txt records.
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        p = os.path.join(d, 'p.json')
        with open(p, 'w') as fh:
            fh.write(obj if isinstance(obj, str) else json.dumps(obj))
        return p

    def test_fresh_stale_missing_unreadable_and_undated(self):
        _, st, age = so.load_payload(self.write(payload(ss_row())), NOW)
        self.assertEqual((st, age), ('applied', 1800))
        _, st, age = so.load_payload(self.write(payload(ss_row(), read_at='2026-12-08T08:00:00Z')), NOW)
        # The window is 24 hours, so the fixture's read time moves with it: this
        # asserts that a payload past the window is not used, and 28 hours is past it. The assertion is unchanged.
        self.assertEqual((st, age), ('stale', 28 * 3600))
        self.assertEqual(so.load_payload('/nonexistent/p.json', NOW)[1], 'missing')
        self.assertEqual(so.load_payload(self.write('{not json'), NOW)[1], 'unreadable')
        self.assertEqual(so.load_payload(self.write({'rows': []}), NOW)[1], 'no_read_time')

    def test_no_usable_payload_adds_nothing_and_says_why(self):
        f = fx()
        out = so.apply([f], None, 'stale', 14400)
        self.assertEqual(f['state'], 'none')
        self.assertEqual(out['payload'], 'stale')
        self.assertEqual(out['sides_added'], 0)
        self.assertNotIn('ss_state', f)

    def test_the_builder_calls_it_before_the_counts(self):
        src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts',
                                'build_expected_lineups.py'), encoding='utf-8').read()
        self.assertIn('sofascore_overlay.apply(fixtures', src)
        self.assertLess(src.index('sofascore_overlay.apply(fixtures'), src.index("'sides_predicted': sum("))
        # the call's arguments changed on 2026-12-09 19:35 (the label registry), and an assertion pinned to the exact
        # argument list stops testing the order and starts testing a string. The prefix is what this test is about.
        self.assertLess(src.index('sofascore_overlay.apply(fixtures'), src.index('waiting_counts = mark_waiting(fixtures, now'))
        self.assertIn("'sofascore': ss_summary", src)


if __name__ == '__main__':
    unittest.main()
