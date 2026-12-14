#!/usr/bin/env python3
"""A gate that skips the case it was written for is worse than no gate.

2026-12-10: `match_details/index.json` is a published layer - the app reads it - and nothing judged its age.
`check_layer_freshness.py` looks for `source_read_at` or `generated_at`, the index carried neither, and the layer
was not on any call site's list. The gate's answer for a layer with no number is `True, "… not judged"`, which
exits 0 and reads green in every report. So a layer could sit a week old behind a green gate, which is the same
shape as the guard that skips the case it exists to catch.

Three things are held here: the layers this gate MUST judge are written in the code; a mandatory layer with no
number is a failure rather than a quiet pass; and the index now carries the stamp the gate reads, so the fallback
to `updated_at` is never needed - and when it is used, the message says so, because `updated_at` moves when the
file is written and not when its source was read.
"""
import datetime as dt
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import check_layer_freshness as C  # noqa: E402

_spec = importlib.util.spec_from_file_location('bmdf', os.path.join(ROOT, 'scripts',
                                                                    'build_match_details_feed.py'))
B = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(B)

NOW = dt.datetime(2026, 12, 10, 12, 0, 0, tzinfo=dt.timezone.utc)
NOW_TXT = '2026-12-10T12:00:00'


class TheListIsInTheCode(unittest.TestCase):
    def test_every_mandatory_layer_has_a_number_in_the_limits_file(self):
        with open(os.path.join(ROOT, 'scripts', 'feed_gate', 'limits.json'), encoding='utf-8') as fh:
            table = (json.load(fh) or {}).get('source_read_stale_after_hours') or {}
        missing = [rel for rel in C.MANDATORY_LAYERS if rel not in table]
        self.assertFalse(missing, 'these layers must be judged and have no number: %s' % ', '.join(missing))

    def test_the_index_is_on_the_list(self):
        self.assertIn('match_details/index.json', C.MANDATORY_LAYERS)


class NoNumberIsNotAPass(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        # check() names a layer by its path relative to the repo root, so the temp tree stands in for the repo
        self.root = C.ROOT
        C.ROOT = self.tmp
        self.limits = os.path.join(self.tmp, 'limits.json')
        with open(self.limits, 'w', encoding='utf-8') as fh:
            json.dump({'source_read_stale_after_hours': {}}, fh)

    def tearDown(self):
        C.ROOT = self.root
        shutil.rmtree(self.tmp, ignore_errors=True)

    def layer(self, doc):
        rel = 'match_details/index.json'
        os.makedirs(os.path.join(self.tmp, 'match_details'), exist_ok=True)
        p = os.path.join(self.tmp, rel)
        with open(p, 'w', encoding='utf-8') as fh:
            json.dump(doc, fh)
        return p

    def test_a_mandatory_layer_with_no_number_fails(self):
        ok, msg = C.check(self.layer({'updated_at': '2026-12-10T11:59:00Z'}), self.limits, NOW)
        self.assertFalse(ok, msg)
        self.assertIn('must be judged', msg)

    def test_a_layer_nobody_must_judge_is_still_not_judged(self):
        p = os.path.join(self.tmp, 'some_other.json')
        with open(p, 'w', encoding='utf-8') as fh:
            json.dump({'updated_at': '2026-12-10T11:59:00Z'}, fh)
        ok, msg = C.check(p, self.limits, NOW)
        self.assertTrue(ok, msg)
        self.assertIn('not judged', msg)


class TheAgeIsJudged(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.root = C.ROOT
        C.ROOT = self.tmp
        self.limits = os.path.join(self.tmp, 'limits.json')
        with open(self.limits, 'w', encoding='utf-8') as fh:
            json.dump({'source_read_stale_after_hours': {'match_details/index.json': 3}}, fh)
        os.makedirs(os.path.join(self.tmp, 'match_details'), exist_ok=True)

    def tearDown(self):
        C.ROOT = self.root
        shutil.rmtree(self.tmp, ignore_errors=True)

    def index(self, doc):
        p = os.path.join(self.tmp, 'match_details', 'index.json')
        with open(p, 'w', encoding='utf-8') as fh:
            json.dump(doc, fh)
        return p

    def test_an_index_read_ten_minutes_ago_is_inside_the_limit(self):
        ok, msg = C.check(self.index({'source_read_at': '2026-12-10T11:50:00Z'}), self.limits, NOW)
        self.assertTrue(ok, msg)
        self.assertIn('inside the 3.0 hour limit', msg)

    def test_an_index_whose_source_was_read_six_hours_ago_fails(self):
        ok, msg = C.check(self.index({'source_read_at': '2026-12-10T06:00:00Z'}), self.limits, NOW)
        self.assertFalse(ok, msg)
        self.assertIn('6.0 hours ago', msg)
        self.assertIn('not reading its source', msg)

    def test_a_write_stamp_is_used_only_as_a_labelled_fallback(self):
        ok, msg = C.check(self.index({'updated_at': '2026-12-10T11:55:00Z'}), self.limits, NOW)
        self.assertTrue(ok, msg)
        self.assertIn('fallback stamp', msg)

    def test_the_main_exit_code_follows_the_verdict(self):
        p = self.index({'source_read_at': '2026-12-10T06:00:00Z'})
        self.assertEqual(C.main(['--layer', p, '--limits', self.limits, '--now', NOW_TXT]), 1)
        p = self.index({'source_read_at': '2026-12-10T11:50:00Z'})
        self.assertEqual(C.main(['--layer', p, '--limits', self.limits, '--now', NOW_TXT]), 0)


class TheIndexCarriesTheStamp(unittest.TestCase):
    def test_the_index_says_when_its_source_was_read(self):
        stamps = B.index_stamps('2026-12-10T07:52:18Z', built_at='2026-12-10T08:03:47Z')
        self.assertEqual(stamps['source_read_at'], '2026-12-10T07:52:18Z')
        self.assertEqual(stamps['generated_at'], '2026-12-10T08:03:47Z')
        self.assertEqual(stamps['updated_at'], '2026-12-10T08:03:47Z')

    def test_a_build_that_read_nothing_claims_no_read_time(self):
        stamps = B.index_stamps(None, built_at='2026-12-10T08:03:47Z')
        self.assertNotIn('source_read_at', stamps)


if __name__ == '__main__':
    unittest.main()
