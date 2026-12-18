#!/usr/bin/env python3
"""The repair for the ban's residue covers every published file, not the seven someone thought of.

Owner 2026-12-18 (parent 03:26 Cairo): the sweep walked match_details/ and seven top-level names, and the mark sat in
match_stats.json 10,951 times and match_h2h.json 226 times - a repair that covers the files someone remembered leaves
the rest to be found one at a time. And match_h2h's rows keep no `was`, so their url is rebuilt from the id map or
not at all; the row now stores that id so the next one can be.
"""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import restore_the_urls_the_ban_cut as r  # noqa: E402


class TheSweepCoversTheTree(unittest.TestCase):
    def test_the_patterns_include_the_files_that_carried_the_most(self):
        for pattern in ('*.json', 'match_details/*.json', 'match_details_orphan/*.json', 'pipeline/*.json'):
            self.assertIn(pattern, r.SWEEP)

    def test_the_sweep_can_reach_the_two_biggest(self):
        # the default is what a lane commits; the two files that carried the most are reached by --all or --only
        self.assertIn('match_stats.json', {os.path.basename(p) for p in r.paths(everything=True)})
        self.assertIn('match_h2h.json', {os.path.basename(p) for p in r.paths(only=['match_h2h.json'])})

    def test_another_lane_s_file_is_not_rewritten(self):
        # refresh-match-details run 50197796067 failed on exactly this: the sweep rewrote match_channels.json and the
        # lane may not commit it.
        for p in r.paths():
            self.assertNotEqual('match_channels.json', os.path.basename(p))

    def test_only_names_exactly_what_the_lane_commits(self):
        # refresh-centre 50202102582 refused the push with `uncommitted: match_stats.json match_details_orphan/...`:
        # the sweep rewrote files the lane may not commit.
        got = {os.path.basename(p) for p in r.paths(only=['match_stats.json'])}
        self.assertEqual({'match_stats.json'}, got)

    def test_the_default_is_the_files_this_script_always_covered(self):
        got = {os.path.basename(p) for p in r.paths()}
        self.assertIn('match_center.json', got)
        self.assertNotIn('match_stats.json', got)
        self.assertNotIn('schedule_merge_dec4_7.json', got)

    def test_all_is_the_whole_sweep(self):
        got = {os.path.basename(p) for p in r.paths(everything=True)}
        self.assertIn('match_stats.json', got)

    def test_health_is_not_rewritten(self):
        for p in r.paths():
            self.assertNotIn('/health/', p.replace(os.sep, '/'), 'a record of a past build is not a served value')


class TheH2hPageIsRebuiltFromTheId(unittest.TestCase):
    def test_a_row_with_no_was_is_rebuilt_from_the_id_map(self):
        with open(os.path.join(ROOT, 'data', 'fotmob_match_ids.json'), encoding='utf-8') as f:
            ids = (json.load(f) or {}).get('ids') or {}
        key = next((k for k, v in ids.items() if (v or {}).get('fotmob_id')), None)
        self.assertTrue(key, 'the id map carries no id to test with')
        doc = {'fixtures': [{'match_key': key, 'source_url': r.MARK, 'source': 'FotMob match page'}]}
        counts = {'restored': 0, 'left_alone': 0}
        r.restore_the_h2h_pages(doc, counts)
        self.assertEqual('https://www.fotmob.com/match/%s' % ids[key]['fotmob_id'],
                         doc['fixtures'][0]['source_url'])
        self.assertEqual('data/fotmob_match_ids.json', doc['fixtures'][0]['url_rebuilt_from'])

    def test_a_row_with_no_id_is_left_alone_and_counted(self):
        doc = {'fixtures': [{'match_key': 'no-such-key', 'source_url': r.MARK}]}
        counts = {'restored': 0, 'left_alone': 0}
        r.restore_the_h2h_pages(doc, counts)
        self.assertEqual(r.MARK, doc['fixtures'][0]['source_url'])
        self.assertEqual(1, counts['left_alone'])


if __name__ == '__main__':
    unittest.main()
