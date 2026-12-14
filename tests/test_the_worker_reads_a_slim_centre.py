"""The worker needs two fields from the centre, so the file it parses carries two fields.

Owner 2026-12-14 (parent 09:48 Cairo): `match_center.json` passed the worker's own parse limit (9,061,986 bytes
against `MC_MAX_BYTES = 8*1024*1024` at worker.js:2722), and every route that needs the centre overlay is served
without it. The bundle reads the parsed centre for exactly two things - `generated_utc`, and `matches[].legacy_keys`
for the legacy half of the key bridge - so a slim file is enough, and the limit does not have to move.
"""
import importlib.util
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))


def load():
    spec = importlib.util.spec_from_file_location(
        'bcs', os.path.join(ROOT, 'scripts', 'build_center_slim.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


B = load()


class TheWorkerReadsASlimCentre(unittest.TestCase):
    def test_only_the_two_fields_the_worker_reads_are_kept(self):
        doc = {'schema': 1, 'generated_utc': '2026-12-14T07:43:19Z',
               'matches': [{'match_key': 'a|b|ys:1|ys:2', 'legacy_keys': ['old-1', 'old-2'],
                            'scorers': {'home': [{'player': 'x'}]}, 'score': {'home': 1, 'away': 0},
                            'status': 'finished'}]}
        out = B.slim(doc)
        self.assertEqual(out['generated_utc'], '2026-12-14T07:43:19Z')
        self.assertEqual(out['matches'], [{'match_key': 'a|b|ys:1|ys:2', 'legacy_keys': ['old-1', 'old-2']}])
        self.assertNotIn('scorers', json.dumps(out))
        self.assertNotIn('finished', json.dumps(out))

    def test_a_match_with_no_key_is_skipped_rather_than_written_without_one(self):
        out = B.slim({'matches': [{'legacy_keys': ['x']}, {'match_key': 'k'}]})
        self.assertEqual([m['match_key'] for m in out['matches']], ['k'])

    def test_a_match_with_no_legacy_keys_still_gets_an_empty_list(self):
        out = B.slim({'matches': [{'match_key': 'k'}]})
        self.assertEqual(out['matches'][0]['legacy_keys'], [])

    def test_the_slim_file_is_smaller_than_the_parse_limit_by_a_wide_margin(self):
        path = os.path.join(ROOT, 'match_center.slim.json')
        if not os.path.exists(path):
            self.skipTest('no slim file written yet')
        size = os.path.getsize(path)
        self.assertLess(size, 8 * 1024 * 1024, 'the slim file must fit the worker limit')
        self.assertLess(size, 2 * 1024 * 1024, 'measured 76,862 bytes on 2026-12-14; a megabyte means a field crept in')

    def test_every_row_of_the_slim_file_carries_the_two_fields_and_nothing_else(self):
        path = os.path.join(ROOT, 'match_center.slim.json')
        if not os.path.exists(path):
            self.skipTest('no slim file written yet')
        d = json.load(open(path, encoding='utf-8'))
        self.assertTrue(d['matches'])
        for m in d['matches']:
            self.assertEqual(set(m), {'match_key', 'legacy_keys'}, m.get('match_key'))


if __name__ == '__main__':
    unittest.main(verbosity=2)
