#!/usr/bin/env python3
"""A row that never started leaves the live file once its own window has passed, and says why.

Owner 2026-12-18 (parent 09:56 EET). Nine rows in the served `match_live.json` read `status: scheduled` with
`status_note: delayed`, kickoff `2026-12-17T20:00Z`, **717 minutes old**, their `read_at_utc` frozen at 18:24-18:27Z -
while the centre carried all nine as `finished` with a score. The rule `max_kick_min = 210` was correct and was not
reaching them: `live_scope.drop_out_of_scope` applied it to the rows a run READ, and these had left the read window
hours earlier, so nothing re-evaluated them.

Two halves, and both are tested here: the scope drops the row and records its key, status and age; the guard fails a
published file that still carries one.
"""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import guard_a_live_row_that_never_started as G  # noqa: E402
import live_scope  # noqa: E402

NOW = '2026-12-18T07:00:00Z'


def _live():
    return {'generated_utc': NOW, 'rows': [
        {'match_key': '2026-12-17|20:00|ys:8687|ys:9752', 'status': 'scheduled', 'status_note': 'delayed',
         'kickoff_utc': '2026-12-17T20:00:00Z', 'read_at_utc': '2026-12-17T18:26:55Z'},
        {'match_key': '2026-12-18|13:00|ys:1|ys:2', 'status': 'scheduled',
         'kickoff_utc': '2026-12-18T13:00:00Z', 'read_at_utc': '2026-12-18T06:50:00Z'},
        {'match_key': '2026-12-17|18:00|ys:3|ys:4', 'status': 'finished',
         'kickoff_utc': '2026-12-17T18:00:00Z', 'read_at_utc': '2026-12-17T18:10:00Z'},
    ]}


class ARowThatNeverStartedLeaves(unittest.TestCase):
    def test_the_scope_drops_it_and_records_the_key_and_the_reason(self):
        live = _live()
        centre = [{'match_key': r['match_key']} for r in live['rows']]
        live_scope.drop_out_of_scope(live, centre, NOW, read_keys=set(), window_min=210, window_source='test')
        keys = [r['match_key'] for r in live['rows']]
        self.assertNotIn('2026-12-17|20:00|ys:8687|ys:9752', keys)
        self.assertIn('2026-12-18|13:00|ys:1|ys:2', keys, 'a fixture that has not kicked off yet was dropped')
        self.assertIn('2026-12-17|18:00|ys:3|ys:4', keys, 'a finished row was dropped')
        self.assertEqual(live['rows_dropped_never_started'], 1)
        self.assertEqual(live['rows_dropped_never_started_this_cycle'], 1)
        rec = live['rows_dropped_never_started_keys'][0]
        self.assertEqual(rec['match_key'], '2026-12-17|20:00|ys:8687|ys:9752')
        self.assertEqual(rec['status'], 'scheduled')
        self.assertIn('has not started', rec['why'])
        self.assertEqual(rec['dropped_at'], NOW)

    def test_the_guard_fails_a_file_that_still_carries_one(self):
        # the row is already past the window at the file's own stamp, so this is not a cycle boundary
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'match_live.json')
            with open(path, 'w', encoding='utf-8') as fh:
                json.dump(_live(), fh)
            self.assertEqual(G.main([path, '--max-kick-min', '210']), 1)

    def test_the_guard_passes_once_the_row_is_gone(self):
        live = _live()
        live['rows'] = [r for r in live['rows'] if r['status'] == 'finished']
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'match_live.json')
            with open(path, 'w', encoding='utf-8') as fh:
                json.dump(live, fh)
            self.assertEqual(G.main([path, '--max-kick-min', '210']), 0)

    def test_a_row_inside_the_window_is_not_touched_by_this_rule(self):
        live = {'rows': [{'match_key': '2026-12-18|06:00|ys:5|ys:6', 'status': 'scheduled',
                          'kickoff_utc': '2026-12-18T06:00:00Z'}]}
        live_scope.drop_out_of_scope(live, [{'match_key': '2026-12-18|06:00|ys:5|ys:6'}], NOW,
                                     read_keys=set(), window_min=210, window_source='test')
        self.assertEqual(len(live['rows']), 1)




class ThePausedPathAppliesItToo(unittest.TestCase):
    """The branch that runs on a quiet morning returned before the scope filter, which is why nine rows sat 717 minutes.

    Owner 2026-12-18 (parent 09:56 EET): the live lane was succeeding every five minutes while those nine stayed, and
    the reason is this branch - `drop_out_of_scope` is below it in `main()`. The rule is one function now, called from
    both paths, and this asserts the paused path names it.
    """

    def test_the_paused_path_calls_the_rule(self):
        path = os.path.join(ROOT, 'scripts', 'live_from_lane.py')
        with open(path, encoding='utf-8') as fh:
            body = '\n'.join(ln for ln in fh.read().splitlines() if not ln.strip().startswith('#'))
        self.assertIn('live_scope.drop_rows_that_never_started(', body)

    def test_the_scope_filter_uses_the_same_function(self):
        path = os.path.join(ROOT, 'scripts', 'live_scope.py')
        with open(path, encoding='utf-8') as fh:
            body = fh.read()
        self.assertEqual(body.count('def drop_rows_that_never_started('), 1)
        self.assertIn('drop_rows_that_never_started(live, now_utc or _now(), window_min)', body)




class TheGuardNamesAMatchRowByItsMatch(unittest.TestCase):
    """The identity map is keyed by the served name; the live lane calls the guard with an absolute path.

    Owner 2026-12-18 (parent 10:27 EET). Run 50256068078 refused the nine dropped rows as
    `channel_id=beinsports1#22` and the like - a key no kickoff can be read from, so the window could not prove they
    were over. `IDENTITY_BY_FILE` is keyed by `match_live.json`, and the lane passes
    `/home/runner/work/.../match_live.json`, so the lookup missed and the generic order (which starts at
    `channel_id`) named a match row by its broadcaster.
    """

    def test_the_same_row_has_the_same_name_whatever_path_shape(self):
        import guard_content_not_lost as G
        row = {'match_key': '2026-12-01|20:00|ys:1|ys:2', 'channel_id': 'beinsports1', 'status': 'finished'}
        self.assertEqual(G.row_identity(row, 0, 'match_live.json'), 'match_key=2026-12-01|20:00|ys:1|ys:2')
        self.assertEqual(G.row_identity(row, 0, '/home/runner/work/x/match_live.json'),
                         'match_key=2026-12-01|20:00|ys:1|ys:2')




class TheRecordIsALedger(unittest.TestCase):
    """The drop record survives the cycle that made it, and it is bounded.

    Owner 2026-12-18 (parent 10:40 EET): a key that appears only in the cycle that dropped it is gone by the time
    anyone asks why a row disappeared, and a count that returns to zero when nothing was dropped reads as "no row was
    ever removed". So the last 50 drops are carried forward with their age, reason and time, and the number beside
    them is the size of that ledger - not this cycle's tally, which is published separately.
    """

    def _cycle(self, live, keys, now):
        centre = [{'match_key': k} for k in keys]
        live_scope.drop_rows_that_never_started(live, now, 210) if False else None
        live_scope.drop_out_of_scope(live, centre, now, read_keys=set(), window_min=210, window_source='test')

    def test_a_drop_is_still_recorded_on_a_later_cycle_that_drops_nothing(self):
        live = {'rows': [{'match_key': '2026-12-17|20:00|ys:1|ys:2', 'status': 'scheduled',
                          'kickoff_utc': '2026-12-17T20:00:00Z'}]}
        self._cycle(live, ['2026-12-17|20:00|ys:1|ys:2'], NOW)
        self.assertEqual(live['rows_dropped_never_started'], 1)
        self._cycle(live, ['2026-12-18|13:00|ys:3|ys:4'], '2026-12-18T07:10:00Z')
        self.assertEqual(live['rows_dropped_never_started'], 1, 'the ledger was wiped by a quiet cycle')
        self.assertEqual(live['rows_dropped_never_started_this_cycle'], 0)
        self.assertEqual(live['rows_dropped_never_started_keys'][0]['match_key'], '2026-12-17|20:00|ys:1|ys:2')

    def test_the_ledger_keeps_at_most_fifty(self):
        live = {'rows': []}
        for i in range(60):
            live['rows'].append({'match_key': '2026-12-17|20:%02d|ys:%d|ys:%d' % (i, i, i + 1),
                                 'status': 'scheduled', 'kickoff_utc': '2026-12-17T20:00:00Z'})
        self._cycle(live, [r['match_key'] for r in live['rows']], NOW)
        self.assertEqual(len(live['rows_dropped_never_started_keys']), 50)
        self.assertEqual(live['rows_dropped_never_started'], 50)




class TheGuardMeasuresTheFileOwnMoment(unittest.TestCase):
    """A row that crosses the window between two cycles is not a frozen file.

    Owner 2026-12-19 (parent 16:33 EET). Five rows at a 11:00 kickoff read 199 minutes at the lane's 14:19 write -
    inside the 210-minute window - and 213 minutes when the guard ran at 14:33. The guard measured every row against
    its own clock and called the file frozen for a row that had crossed the line in the thirteen minutes since the
    write. The file is a statement about its own moment, so `generated_utc` is the first clock.
    """

    def _doc(self, stamp, kickoff):
        return {'generated_utc': stamp,
                'rows': [{'match_key': 'k', 'status': 'scheduled', 'kickoff_utc': kickoff,
                          'read_at_utc': stamp}]}

    def test_past_the_window_at_the_files_own_stamp_is_red(self):
        import datetime as dt
        now = dt.datetime.now(dt.timezone.utc)
        stamp = (now - dt.timedelta(minutes=5)).strftime('%Y-%m-%dT%H:%M:%SZ')
        kickoff = (now - dt.timedelta(minutes=300)).strftime('%Y-%m-%dT%H:%M:%SZ')
        self.assertEqual(len(G.offenders(self._doc(stamp, kickoff), 210)), 1)

    def test_a_row_that_crossed_the_line_after_the_write_is_not_red(self):
        import datetime as dt
        now = dt.datetime.now(dt.timezone.utc)
        # written 14 minutes ago, kickoff 205 minutes ago: inside the window at the write, just past it now
        stamp = (now - dt.timedelta(minutes=14)).strftime('%Y-%m-%dT%H:%M:%SZ')
        kickoff = (now - dt.timedelta(minutes=205)).strftime('%Y-%m-%dT%H:%M:%SZ')
        self.assertEqual(G.offenders(self._doc(stamp, kickoff), 210), [])


if __name__ == '__main__':
    unittest.main()
