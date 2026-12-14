#!/usr/bin/env python3
"""The centre guard blocks on the fixtures he asked for, not on the fixtures his scope dropped.

2026-12-10: the guard read 367 missing and blocked on all of them. 365 of those had been dropped on purpose by
the 34-competition filter and declared in data/scope_dropped.json, so the lane was red for a decision rather than
for a defect, and a real loss could not be told from it. These tests hold the two facts apart: a fixture outside
his scope is reported and does not block, a fixture inside it still blocks, and a competition string the filter
cannot classify still blocks, because silence is not a verdict.

The other two fixtures the guard called missing were the same two U17 semi-finals under a corrected kickoff
minute - present in the centre, drawn under the centre's key. They are printed with both keys and do not block;
a fixture that is absent under every key still does.
"""
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, 'scripts'))

import centre_guard as G  # noqa: E402

SCOPE = ({'الدوري الإسباني'}, {'دوري بعيد'}, set())


def channel_row(home, away, kickoff, hid, aid, competition):
    return {'match_key': '%s|%s|ys:%s|ys:%s' % (kickoff[:10], kickoff[11:16], hid, aid),
            'kickoff_utc': kickoff, 'home_name_ar': home, 'away_name_ar': away,
            'home': home, 'away': away, 'competition': competition}


def centre_row(home, away, kickoff, hid, aid):
    return {'match_key': '%s|%s|ys:%s|ys:%s' % (kickoff[:10], kickoff[11:16], hid, aid),
            'kickoff_utc': kickoff, 'home_ar': home, 'away_ar': away,
            'home_team_id': int(hid), 'away_team_id': int(aid)}


class ScopeSplit(unittest.TestCase):
    def test_a_fixture_in_a_competition_his_scope_dropped_is_not_a_lost_row(self):
        rows = [channel_row('أ', 'ب', '2026-12-11T17:00:00Z', 1, 2, 'دوري بعيد')]
        kept, dropped = G.scope_split(rows, scope=SCOPE)
        self.assertEqual(kept, [])
        self.assertEqual(len(dropped), 1)
        self.assertEqual(dropped[0]['reason'], 'out_of_scope_34')
        self.assertEqual(dropped[0]['match_key'], '2026-12-11|17:00|ys:1|ys:2')

    def test_a_fixture_in_his_scope_is_still_a_lost_row(self):
        rows = [channel_row('أ', 'ب', '2026-12-11T17:00:00Z', 1, 2, 'الدوري الإسباني')]
        kept, dropped = G.scope_split(rows, scope=SCOPE)
        self.assertEqual(len(kept), 1)
        self.assertEqual(dropped, [])

    def test_a_competition_the_filter_never_classified_blocks_instead_of_passing(self):
        rows = [channel_row('أ', 'ب', '2026-12-11T17:00:00Z', 1, 2, 'دوري مش معروف')]
        kept, dropped = G.scope_split(rows, scope=SCOPE)
        self.assertEqual(len(kept), 1)
        self.assertEqual(dropped, [])
        self.assertTrue(kept[0].get('scope_unresolved'))

    def test_an_unreadable_scope_table_excuses_nothing(self):
        rows = [channel_row('أ', 'ب', '2026-12-11T17:00:00Z', 1, 2, 'دوري بعيد')]
        kept, dropped = G.scope_split(rows, scope=(None, set(), set()))
        self.assertEqual(len(kept), 1)
        self.assertEqual(dropped, [])


class OtherKickoff(unittest.TestCase):
    def test_the_same_two_ids_under_another_minute_is_not_a_lost_row(self):
        channels = channel_row('إسبانيا تحت 17', 'السنغال تحت 17', '2026-12-10T13:30:00Z', 6585, 1068865,
                               'كأس العالم تحت 17 سنة')
        centre_row_ = centre_row('إسبانيا تحت 17', 'السنغال تحت 17', '2026-12-10T13:00:00Z', 6585, 1068865)
        centre = {G.match_identity.identity_of(centre_row_): centre_row_}
        same, gone = G.same_fixture_other_kickoff([channels], centre)
        self.assertEqual(gone, [])
        self.assertEqual(len(same), 1)
        self.assertEqual(same[0][0]['match_key'], '2026-12-10|13:30|ys:6585|ys:1068865')
        self.assertEqual(same[0][2]['match_key'], '2026-12-10|13:00|ys:6585|ys:1068865')

    def test_a_fixture_absent_under_every_key_is_still_lost(self):
        channels = channel_row('أ', 'ب', '2026-12-11T17:00:00Z', 11, 22, 'الدوري الإسباني')
        centre_row_ = centre_row('ج', 'د', '2026-12-11T17:00:00Z', 33, 44)
        centre = {G.match_identity.identity_of(centre_row_): centre_row_}
        same, gone = G.same_fixture_other_kickoff([channels], centre)
        self.assertEqual(same, [])
        self.assertEqual(len(gone), 1)

    def test_the_same_ids_on_another_day_are_not_excused(self):
        """A cup tie and a league tie between the same clubs are two fixtures, and only the day tells them apart."""
        channels = channel_row('أ', 'ب', '2026-12-11T17:00:00Z', 11, 22, 'الدوري الإسباني')
        centre_row_ = centre_row('أ', 'ب', '2026-12-18T17:00:00Z', 11, 22)
        centre = {G.match_identity.identity_of(centre_row_): centre_row_}
        same, gone = G.same_fixture_other_kickoff([channels], centre)
        self.assertEqual(same, [])
        self.assertEqual(len(gone), 1)


class TheBlock(unittest.TestCase):
    """The guard's exit code, driven by the rows he asked for rather than by the channel layer's size."""

    def _run(self, channels, centre):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        cwd = os.getcwd()
        try:
            os.chdir(tmp)
            with open('match_channels.json', 'w', encoding='utf-8') as f:
                json.dump({'matches': channels}, f, ensure_ascii=False)
            with open('match_center.json', 'w', encoding='utf-8') as f:
                json.dump({'matches': centre}, f, ensure_ascii=False)
            os.makedirs('match_details')
            with open(os.path.join('match_details', 'index.json'), 'w', encoding='utf-8') as f:
                json.dump({'matches': {m['match_key']: {} for m in centre}}, f)
            old_split, old_prev, old_compare = G.scope_split, G.previous_centre, G.guard_baseline.compare
            G.scope_split = lambda rows, scope=SCOPE: old_split(rows, scope=scope)
            G.previous_centre = lambda: None
            # this test judges the block, not the recorded sizes: the baseline is compared by its own test
            G.guard_baseline.compare = lambda *a, **k: True
            buf = io.StringIO()
            try:
                with redirect_stdout(buf):
                    rc = G.main([])
            finally:
                G.scope_split, G.previous_centre, G.guard_baseline.compare = old_split, old_prev, old_compare
            return rc, buf.getvalue()
        finally:
            os.chdir(cwd)

    def test_a_channel_fixture_outside_his_scope_does_not_fail_the_guard(self):
        channels = [channel_row('أ', 'ب', '2026-12-11T17:00:00Z', 1, 2, 'دوري بعيد')]
        rc, out = self._run(channels, [])
        self.assertEqual(rc, 0, out[-2000:])
        self.assertIn('out of scope: 1', out)
        self.assertNotIn('BLOCKING', out)

    def test_a_channel_fixture_inside_his_scope_still_fails_the_guard(self):
        channels = [channel_row('أ', 'ب', '2026-12-11T17:00:00Z', 1, 2, 'الدوري الإسباني')]
        rc, out = self._run(channels, [])
        self.assertEqual(rc, 1)
        self.assertIn('BLOCKING centre_guard: 1 fixture(s) in his scope', out)


if __name__ == '__main__':
    unittest.main()
