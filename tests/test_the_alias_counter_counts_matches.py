"""`seen_in_matches` counts matches, not broadcast entries, and not one file.

2026-12-17 (parent 00:42 EET). The field counted broadcast entries in `match_channels.json` - one file, the whole
file, frozen at generation: it said 5 for `إم بي سي شاهد رياضة` while the centre carried that label on 50 fixtures,
and 36 entries in the lane file on the day it was read. A field called `seen_in_matches` now counts distinct
fixtures in `match_center.json`, deduped by match key, so a row that names the label twice is one match.
"""
import importlib.util
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))


def load_module():
    spec = importlib.util.spec_from_file_location('bsv_counter', os.path.join(ROOT, 'scripts', 'build_match_sat_verified.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


V = load_module()

LABEL = 'إم بي سي شاهد رياضة'


class TheCounterCountsMatches(unittest.TestCase):
    def build_with(self, centre_rows, lane_rows):
        docs = {
            'match_center.json': {'matches': centre_rows},
            'match_channels.json': {'matches': lane_rows},
            'channels_frequencies.json': {'channels': []},
            'channel_alias_ar.json': {'aliases': []},
        }
        original = V.load
        V.load = lambda n: docs.get(n, {'matches': [], 'channels': [], 'aliases': []})
        try:
            return V.build()[0]
        finally:
            V.load = original

    def row(self, key, labels):
        return {'match_key': key, 'channels': [{'name': lab} for lab in labels]}

    def test_a_row_that_names_the_label_twice_is_one_match(self):
        doc = self.build_with([self.row('m1', [LABEL, LABEL])], [])
        row = [a for a in doc['aliases'] if a['app_name'] == LABEL][0]
        self.assertEqual(row['seen_in_matches'], 1, 'two channel entries on one fixture are one match')

    def test_two_fixtures_are_two_matches(self):
        doc = self.build_with([self.row('m1', [LABEL]), self.row('m2', [LABEL])], [])
        row = [a for a in doc['aliases'] if a['app_name'] == LABEL][0]
        self.assertEqual(row['seen_in_matches'], 2)

    def test_two_rows_for_one_match_key_are_one_match(self):
        doc = self.build_with([self.row('m1', [LABEL]), self.row('m1', [LABEL])], [])
        row = [a for a in doc['aliases'] if a['app_name'] == LABEL][0]
        self.assertEqual(row['seen_in_matches'], 1, 'the same match key twice is still one match')

    def test_the_count_comes_from_the_centre_not_from_the_lane_file(self):
        lane = [{'match_key': 'l%d' % i, 'broadcasts': [{'channel': LABEL}]} for i in range(5)]
        doc = self.build_with([self.row('m1', [LABEL]), self.row('m2', [LABEL])], lane)
        row = [a for a in doc['aliases'] if a['app_name'] == LABEL][0]
        self.assertEqual(row['seen_in_matches'], 2)

    def test_a_label_only_the_lane_carries_is_still_listed_with_zero(self):
        lane = [{'match_key': 'l1', 'broadcasts': [{'channel': 'قناة في اللين بس'}]}]
        doc = self.build_with([self.row('m1', [LABEL])], lane)
        row = [a for a in doc['aliases'] if a['app_name'] == 'قناة في اللين بس'][0]
        self.assertEqual(row['seen_in_matches'], 0, 'listed, and honest about having no centre match')


if __name__ == '__main__':
    unittest.main(verbosity=2)
