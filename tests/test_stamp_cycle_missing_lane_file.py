#!/usr/bin/env python3
"""A lane whose file is not in the tree is named and skipped, never a crash in the writer.

2026-12-09: ys_lineups.json was deleted at 07:24:58Z (64ec09c98, "a file nothing reads") and the `lineups` lane
stayed in LANE_FILES. own_time() returns None when the file cannot be read, and main() unpacked that None, so the
script died before it wrote: cycle_stamp.json stopped moving at 07:35:14Z and the worker served a frozen
x-cycle-at for eleven hours. The publisher fixed violations() - the --check path - and left main() crashing, so
the next run reports a clean check while the file it checks is never written.

Two cases, both required: a missing lane file must not stop the run, and a lane file that is there must still be
stamped from its own time. The second is here because a fix that made the loop skip every lane would pass the
first one.
"""
import contextlib
import importlib.util
import io
import json
import os
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LANES = ('lineups', 'scores', 'channels', 'stats', 'kickoff')


def run_stamp_cycle(files):
    """Run stamp_cycle.main() in a temp tree holding these files, and give back what it wrote."""
    d = tempfile.mkdtemp()
    doc = {
        'source': 'broadcast-cycle',
        'cycle_at': '2026-12-09T07:35:14Z',
        'cycle_epoch': 1796801714,
        'lanes': {k: {'last_run_at': '2026-12-09T05:00:00Z', 'cadence_min': 30,
                      'ran_this_cycle': False, 'ran_this_cycle_as_of': '2026-12-09T07:35:14Z'} for k in LANES},
    }
    with open(os.path.join(d, 'cycle_stamp.json'), 'w', encoding='utf-8') as f:
        json.dump(doc, f)
    for name, body in files.items():
        with open(os.path.join(d, name), 'w', encoding='utf-8') as f:
            json.dump(body, f)
    cwd = os.getcwd()
    out = io.StringIO()
    # LANE_FILES is built from the tree at import time, so the chdir comes before the module is loaded.
    os.chdir(d)
    try:
        spec = importlib.util.spec_from_file_location(
            'stamp_cycle_under_test', os.path.join(ROOT, 'scripts', 'stamp_cycle.py'))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        with contextlib.redirect_stdout(out):
            rc = mod.main()
    finally:
        os.chdir(cwd)
    with open(os.path.join(d, 'cycle_stamp.json'), encoding='utf-8') as f:
        return rc, out.getvalue(), json.load(f)


class AMissingLaneFile(unittest.TestCase):
    def test_the_lane_is_named_and_the_run_goes_on(self):
        rc, out, doc = run_stamp_cycle({'match_live.json': {'updated_at': '2026-12-09T08:10:00Z'}})
        self.assertIn('NO-OWN-FILE | lineups', out)
        self.assertIn('expected_lineups.json', out)
        # the run reached the lanes that do have a file, and wrote
        self.assertEqual(doc['lanes']['scores']['last_run_at'], '2026-12-09T08:10:00Z')
        self.assertEqual(rc, 2, 'the file was written and the run still says a lane it tracks has no file')

    def test_a_lane_file_that_is_there_is_still_stamped_from_its_own_time(self):
        rc, out, doc = run_stamp_cycle({'expected_lineups.json': {'generated_utc': '2026-12-09T08:05:00Z'},
                                        'match_live.json': {'updated_at': '2026-12-09T08:10:00Z'}})
        self.assertNotIn('NO-OWN-FILE | lineups', out)
        self.assertEqual(doc['lanes']['lineups']['last_run_at'], '2026-12-09T08:05:00Z')
        self.assertEqual(doc['lanes']['scores']['last_run_at'], '2026-12-09T08:10:00Z')


if __name__ == '__main__':
    unittest.main()
