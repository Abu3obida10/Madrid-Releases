"""The three published files the provenance guard named must carry the commit that built them.

Owner 2026-12-19 (parent 21:56 EET): run 50528466013 failed at 19:36:22Z with

    published provenance: 3 published file(s) at HEAD name no commit that built them (no built_from_sha):
    match_center.slim.json, match_goals.json, sources.json

and the centre stopped publishing: 50 minutes old while every lane below it kept building. The guard is right - a
file with no author is unknown - and the order was wrong: it landed before these three writers named one. All three
wrote with plain `json.dump` instead of `save_feed`, which is the one writer that had been taught to stamp.

This is the test that owns the field on the served projection. The other two writers are covered the same way and
their own tests come with them.
"""
import importlib.util
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
MODULE = os.path.join(HERE, '..', 'scripts', 'build_center_slim.py')


def load():
    # the builders are run as `python3 scripts/<name>.py` in the lane, which puts scripts/ on sys.path; the test
    # stands in for that, it is not testing the import.
    scripts = os.path.join(HERE, '..', 'scripts')
    if os.path.abspath(scripts) not in sys.path:
        sys.path.insert(0, os.path.abspath(scripts))
    spec = importlib.util.spec_from_file_location('build_center_slim_under_test', MODULE)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class TheSlimFileNamesItsCommit(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.m = load()
        self.m.SRC = os.path.join(self.dir, 'match_center.json')
        self.m.OUT = os.path.join(self.dir, 'match_center.slim.json')
        json.dump({'generated_utc': '2026-12-19T19:05:42Z',
                   'matches': [{'key': 'ys:1|ys:2', 'home_ar': 'أ', 'away_ar': 'ب', 'status': 'live'}]},
                  open(self.m.SRC, 'w'))

    def test_the_written_slim_file_carries_built_from_sha(self):
        argv = sys.argv
        sys.argv = ['build_center_slim.py', '--write']
        try:
            self.m.main()
        finally:
            sys.argv = argv
        out = json.load(open(self.m.OUT))
        self.assertTrue(out.get('built_from_sha'), 'a published file with no author is unknown, not published')
        self.assertEqual(len(out['built_from_sha']), 40, 'the field is the commit, not a label')
        self.assertIn(out.get('built_from_sha_state'), ('on_a_remote_branch', 'unpublished_local'))


if __name__ == '__main__':
    unittest.main()
