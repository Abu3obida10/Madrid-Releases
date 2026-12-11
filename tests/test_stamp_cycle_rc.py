#!/usr/bin/env python3
"""The writer's exit code has to tell "I wrote" from "I died".

1 already meant "the file changed". A crash left Python's own 1 behind, so a dead writer and a working one
reported the same number, and the workflow's `set +e` plus "nothing to commit" turned the dead one green:
cycle-stamp run 48374990924 on cb42576ad, 2026-12-09 18:32:09Z, every step green, nothing committed, while
cycle_stamp.json sat at 07:35:14Z.

So: 0 nothing changed, 1 changed, 2 the writer crashed or a lane it tracks has no file, 3 a lane file moved
without its own time. The two trees below must not report the same code.
"""
import contextlib
import importlib.util
import io
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LANES = ('lineups', 'scores', 'channels', 'stats', 'kickoff')


def stamp_tree(owner, files, cycle_stamp=None):
    """Run the module against a temp tree holding these files. Give back (code, stdout, err, tree).

    the tree is removed when the calling test ends. `owner` is the TestCase, because a
    helper that makes a directory on every call is where the suite's temp-dir count came from.
    """
    d = tempfile.mkdtemp()
    owner.addCleanup(shutil.rmtree, d, ignore_errors=True)
    doc = cycle_stamp if cycle_stamp is not None else {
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
    out, err = io.StringIO(), io.StringIO()
    # LANE_FILES is built from the tree at import time, so the chdir comes before the module is loaded.
    os.chdir(d)
    try:
        spec = importlib.util.spec_from_file_location(
            'stamp_cycle_rc_under_test', os.path.join(ROOT, 'scripts', 'stamp_cycle.py'))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = mod.run_main()
    finally:
        os.chdir(cwd)
    return code, out.getvalue(), err.getvalue(), d


class TheCodeSaysWhetherTheWriterWrote(unittest.TestCase):
    def test_a_missing_lane_file_and_a_full_tree_do_not_report_the_same_code(self):
        everything = {'expected_lineups.json': {'generated_utc': '2026-12-09T08:05:00Z'},
                      'match_live.json': {'updated_at': '2026-12-09T08:10:00Z'},
                      'match_channels.json': {'updated_at': '2026-12-09T08:09:00Z'},
                      'match_stats.json': {'updated_at': '2026-12-09T08:08:00Z'},
                      'kickoff_map.json': {'updated_at': '2026-12-09T08:07:00Z'}}
        full, _, _, _ = stamp_tree(self, everything)
        missing, out, _, _ = stamp_tree(self, {'match_live.json': {'updated_at': '2026-12-09T08:10:00Z'}})
        self.assertIn(full, (0, 1), 'a tree with every lane file is a clean run, not a defect')
        self.assertEqual(missing, 2, out)
        self.assertNotEqual(missing, full, 'a lane with no file and a clean tree must not look alike')

    def test_the_stamp_is_still_written_when_a_lane_has_no_file(self):
        code, out, _, d = stamp_tree(self, {'match_live.json': {'updated_at': '2026-12-09T08:10:00Z'}})
        self.assertEqual(code, 2)
        with open(os.path.join(d, 'cycle_stamp.json'), encoding='utf-8') as f:
            doc = json.load(f)
        self.assertEqual(doc['lanes']['scores']['last_run_at'], '2026-12-09T08:10:00Z')
        self.assertIn('NO-OWN-FILE | lineups', out)

    def test_a_crash_is_two_and_not_one(self):
        # a list where the document belongs: load() hands it back, main() dies on it
        code, _, err, _ = stamp_tree(self, {'match_live.json': {'updated_at': '2026-12-09T08:10:00Z'}},
                                     cycle_stamp=['not', 'a', 'document'])
        self.assertEqual(code, 2, err)
        self.assertIn('Traceback', err)


if __name__ == '__main__':
    unittest.main()
