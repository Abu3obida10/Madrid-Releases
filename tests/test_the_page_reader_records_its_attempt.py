"""The early-read store has a writer now, and an attempt that named nothing still says it was made.

Pipeline parent 2026-12-11: `pipeline/channel_early_reads.json` had a reader and no writer. It sat at
2026-12-09T22:15Z while 93 of the 95 fixtures inside 48 hours had never been read at all, and `read_attempted_at`
had nothing to record - a field nobody writes is null forever and a counter over it reads zero without knowing
anything. The lane that already opens each followed fixture's own page records the attempt now.
"""
import importlib.util
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
spec = importlib.util.spec_from_file_location('rysp', os.path.join(ROOT, 'scripts', 'read_ys_match_pages.py'))
rysp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rysp)
spec2 = importlib.util.spec_from_file_location('cm_attempt', os.path.join(ROOT, 'scripts', 'channel_merge.py'))
cm = importlib.util.module_from_spec(spec2)
spec2.loader.exec_module(cm)


class TheLaneRecordsTheAttempt(unittest.TestCase):
    def test_a_read_that_named_no_channel_is_recorded_with_its_own_time(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'channel_early_reads.json')
            json.dump({'rows': [{'match_key': 'other', 'channel_state': 'named', 'channel_ar': 'x'}]},
                      open(path, 'w', encoding='utf-8'))
            entry = rysp.record_early_read('2026-12-11|12:00|ys:1|ys:2', 'https://example/1',
                                           '2026-12-11T06:00:00Z',
                                           {'kickoff_utc': '2026-12-11T12:00:00Z', 'home_ar': 'أ', 'away_ar': 'ب'},
                                           http_status=200, path=path)
            doc = json.load(open(path, encoding='utf-8'))
        self.assertEqual(entry['channel_state'], 'read_no_channel_box')
        self.assertIsNone(entry['channel_ar'], 'the lane named no channel, so it writes none')
        keys = [r['match_key'] for r in doc['rows']]
        self.assertIn('other', keys, 'a row another writer put there is kept')
        self.assertIn('2026-12-11|12:00|ys:1|ys:2', keys)
        self.assertEqual(doc['generated_utc'], '2026-12-11T06:00:00Z')

    def test_the_same_fixture_read_twice_is_one_row(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'channel_early_reads.json')
            rysp.record_early_read('k', 'u1', '2026-12-11T06:00:00Z', path=path)
            rysp.record_early_read('k', 'u2', '2026-12-11T07:00:00Z', path=path)
            doc = json.load(open(path, encoding='utf-8'))
        self.assertEqual(len(doc['rows']), 1)
        self.assertEqual(doc['rows'][0]['read_at_utc'], '2026-12-11T07:00:00Z')

    def test_the_merge_reads_that_state_as_an_attempt_with_no_channel(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'channel_early_reads.json')
            json.dump({'rows': [{'match_key': 'k', 'channel_state': 'read_no_channel_box',
                                 'read_at_utc': '2026-12-11T06:00:00Z', 'source_url': 'u'}]},
                      open(path, 'w', encoding='utf-8'))
            old = cm.EARLY_READS
            cm.EARLY_READS = path
            try:
                verdicts, health = cm.read_early_page_verdicts()
            finally:
                cm.EARLY_READS = old
        self.assertEqual(verdicts.get('k', {}).get('read_at_utc'), '2026-12-11T06:00:00Z')
        self.assertEqual(health.get('named_no_channel'), 1)


if __name__ == '__main__':
    unittest.main()
