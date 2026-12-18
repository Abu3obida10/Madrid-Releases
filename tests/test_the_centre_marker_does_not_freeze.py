#!/usr/bin/env python3
"""The centre's marker must move while the lane is building.

Owner 2026-12-18 (parent 10:24 EET). Two frozen stretches in the last 25 commits that touched `match_center.json`:
`generated_utc` stayed `03:49:13Z` from 03:55 to 06:36 (2 h 46 min), and three commits sat on one stamp between 00:43
and 02:11. Measured on origin/main, the six commits inside the first stretch (04:23, 05:00, 05:24, 06:01, 06:19,
06:24) are all `live: commentator_ar refresh` - the commentator lane publishing a copy of the centre it never
rebuilt - which is the second-writer defect fixed at `b026cb78`. Since 06:36 every commit on the file is the centre
lane's own and the stamp moves every cycle.

The two clocks are separate facts and are measured apart: `last_read_at` says the lane looked (it is stripped from
the body comparison, so it moves on every write), `generated_utc` says the rows moved. This guard reads the second:
the lane built (`health/centre_build_outcome.json` says when) and the marker did not move.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
import datetime as dt

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import guard_the_centre_marker_is_not_frozen as G  # noqa: E402


def _run(centre, outcome):
    tmp = tempfile.mkdtemp()
    c = os.path.join(tmp, 'match_center.json')
    o = os.path.join(tmp, 'outcome.json')
    with open(c, 'w', encoding='utf-8') as fh:
        json.dump(centre, fh)
    with open(o, 'w', encoding='utf-8') as fh:
        json.dump(outcome, fh)
    return G.main(['--centre', c, '--outcome', o])


def _now_z(minutes_ago=0):
    t = dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=minutes_ago)
    return t.strftime('%Y-%m-%dT%H:%M:%SZ')


class TheMarkerMustNotFreeze(unittest.TestCase):
    def test_a_lane_that_builds_on_a_frozen_marker_is_red(self):
        rc = _run({'generated_utc': _now_z(120), 'last_read_at': _now_z(0), 'matches': []},
                  {'at': _now_z(1), 'outcome': 'wrote'})
        self.assertEqual(rc, 1)

    def test_a_marker_that_moves_is_green(self):
        rc = _run({'generated_utc': _now_z(3), 'last_read_at': _now_z(2), 'matches': []},
                  {'at': _now_z(1), 'outcome': 'wrote'})
        self.assertEqual(rc, 0)

    def test_a_lane_that_has_not_built_is_not_this_guards_business(self):
        # the lane is stopped; a stale marker is then a stale lane, and another guard owns that
        rc = _run({'generated_utc': _now_z(120), 'last_read_at': _now_z(120), 'matches': []},
                  {'at': _now_z(90), 'outcome': 'wrote'})
        self.assertEqual(rc, 0)

    def test_the_message_names_both_stamps_and_the_gap(self):
        tmp = tempfile.mkdtemp()
        c = os.path.join(tmp, 'match_center.json')
        o = os.path.join(tmp, 'outcome.json')
        with open(c, 'w', encoding='utf-8') as fh:
            json.dump({'generated_utc': _now_z(120), 'last_read_at': _now_z(0), 'matches': []}, fh)
        with open(o, 'w', encoding='utf-8') as fh:
            json.dump({'at': _now_z(1)}, fh)
        proc = subprocess.run([sys.executable, os.path.join(ROOT, 'scripts',
                                                            'guard_the_centre_marker_is_not_frozen.py'),
                               '--centre', c, '--outcome', o], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 1)
        self.assertIn('build stamp - marker', proc.stdout)
        self.assertIn('frozen', proc.stdout)


if __name__ == '__main__':
    unittest.main()
