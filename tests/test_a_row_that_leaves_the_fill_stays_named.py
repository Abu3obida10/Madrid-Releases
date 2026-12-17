"""A row that stops needing the match_channels fill stays in data/quarantine.json, marked released and explained.

Owner 2026-12-17 (parent 22:46 Cairo). `cleared` was rebuilt from scratch on every run, so a row the build had
started getting right dropped out of the file - and `data/quarantine.json` is a published file, so the content guard
read that as a row leaving a list of matches. It refused the centre lane on nine runs (#3696-#3709):

    content guard: REFUSED - 2 removal(s) that no `removed:` line declares, in 1 file(s).
      data/quarantine.json (rows:cleared): base_rows 8, local_rows 15, missing_rows 2
        undeclared match_key=2026-12-15|14:50|ys:101911|ys:101919
        undeclared match_key=2026-12-17|17:30|ys:2529|ys:150414

Measured, not assumed: both rows were still in match_center.json with their channel and no failing check
(`row_failures_of` returned [] for each), so nothing was lost. The record was the only thing that disappeared. The
fix keeps the row and writes the reason, so the file never loses a row and no commit declares a removal that never
happened.
"""
import importlib.util
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import guard_content_not_lost as G  # noqa: E402


def load_quarantine():
    spec = importlib.util.spec_from_file_location(
        'qcr', os.path.join(ROOT, 'scripts', 'quarantine_centre_rows.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


Q = load_quarantine()

NOW = '2026-12-17T20:42:00Z'
LATER = '2026-12-17T20:52:00Z'
STAYS = '2026-12-17|18:00|ys:8385|ys:9869'
LEFT_A = '2026-12-15|14:50|ys:101911|ys:101919'
LEFT_B = '2026-12-17|17:30|ys:2529|ys:150414'


def good_row(key, channel='ثمانية 1'):
    """A row the row checks pass, so it never enters `cleared`."""
    return {'match_key': key, 'channel_ar': channel, 'status': 'finished'}


def old_entry(key, value='ثمانية'):
    return {'match_key': key, 'field': 'channel_ar', 'value': value,
            'filled_from': 'match_channels', 'writer': None}


def run(old_state, now=NOW):
    doc = {'matches': [good_row(LEFT_A, 'ثمانية 2'), good_row(LEFT_B, 'ثمانية 1')]}
    new_doc, state = Q.quarantine(doc, None, {'channels': []}, set(), old_state, Q._parse(now))
    return new_doc, state


class ARowThatLeavesTheFillStaysNamed(unittest.TestCase):
    def test_the_two_rows_that_stopped_needing_the_fill_stay_in_the_file(self):
        _doc, state = run({'rows': [], 'cleared': [old_entry(LEFT_A), old_entry(LEFT_B)]})
        keys = [c['match_key'] for c in state['cleared']]
        self.assertEqual(keys, [LEFT_A, LEFT_B])
        for c in state['cleared']:
            self.assertEqual(c['state'], 'released')
            self.assertEqual(c['released_at'], NOW)
            self.assertEqual(c['released_because'], Q.RELEASED_BECAUSE)
        self.assertEqual(state['cleared_this_run'], 0)
        self.assertEqual(state['released'], 2)

    def test_the_released_row_carries_the_channel_the_build_published(self):
        _doc, state = run({'rows': [], 'cleared': [old_entry(LEFT_A)]})
        self.assertEqual(state['cleared'][0]['published_channel_ar'], 'ثمانية 2')

    def test_a_second_run_does_not_redate_the_release(self):
        _doc, first = run({'rows': [], 'cleared': [old_entry(LEFT_A)]})
        _doc, second = run(first, now=LATER)
        self.assertEqual(second['cleared'][0]['released_at'], NOW)
        # the age of the oldest kept row is a measurement of the later run, so it is compared by what it says, not by
        # the bytes: it moves with the clock on purpose (owner, 23:39 Cairo, asked for it to be written at all).
        for state in (first, second):
            state.pop('cleared_max_age_min', None)
            state.pop('cleared_max_age_key', None)
        self.assertEqual(json.dumps(first, sort_keys=True), json.dumps(second, sort_keys=True))

    def test_the_content_guard_finds_nothing_missing_so_the_lane_pushes(self):
        """The exact refusal this fixes: base 2 rows, local 2 rows, missing 0 - with the guard's own window."""
        base = {'schema': 1, 'rows': [], 'cleared': [old_entry(LEFT_A), old_entry(LEFT_B)]}
        _doc, state = run(base)
        res = G.compare('data/quarantine.json', json.dumps(base), json.dumps(state))
        self.assertEqual(res['kind'], 'rows:cleared')
        self.assertEqual(res['missing'], [])
        self.assertEqual(res['counts']['missing_rows'], 0)

    def test_the_window_rule_would_have_refused_the_row_that_is_still_live(self):
        """LEFT_B kicked off 192 minutes before NOW and the guard's window was 210: it may not leave, and now it
        does not leave. This is the row that stopped the lane, kept as the proof the fix is about the file's shape
        and not about the window."""
        gone, still = G.window_scoped_left([LEFT_A, LEFT_B], {}, NOW, 210)
        self.assertEqual(gone, [LEFT_A])
        self.assertEqual(still, [LEFT_B])


if __name__ == '__main__':
    unittest.main()
