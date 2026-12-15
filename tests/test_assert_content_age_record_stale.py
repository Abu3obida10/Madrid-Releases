#!/usr/bin/env python3
"""assert_content_age.py: a stale input is a recorded verdict, a write fault is still a refusal.

Owner 2026-12-15 14:00 Cairo: the channels lane was deadlocked by its own freshness guard. Both of its inputs
(`pipeline/channels_freq_feed.json` 34.5 h, `match_channels.json` 21.3 h) are also its outputs, so the guard refused
to let it build and the files could only get younger by building. Nothing ran between 2026-12-14T14:38Z and this fix.
The rule that resolves it: DATA getting old is recorded and published; a WRITE fault - a missing file, an unreadable
one, a wrong schema, no stamp, a future stamp, or two stamps on one file that disagree - still stops the run.

Run: python3 -m unittest tests.test_assert_content_age_record_stale -v
"""
import datetime as dt
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(HERE, 'scripts', 'assert_content_age.py')
NOW = '2026-12-15T12:00:00Z'


def stamp(hours_ago):
    t = dt.datetime(2026, 12, 15, 12, 0, 0, tzinfo=dt.timezone.utc) - dt.timedelta(hours=hours_ago)
    return t.strftime('%Y-%m-%dT%H:%M:%SZ')


class RecordStale(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix='age-')

    def write(self, name, doc):
        path = os.path.join(self.dir, name)
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(doc, f)
        return path

    def run_guard(self, manifest, *extra):
        mpath = os.path.join(self.dir, 'manifest.json')
        with open(mpath, 'w', encoding='utf-8') as f:
            json.dump(manifest, f)
        out = os.path.join(self.dir, 'verdicts.json')
        proc = subprocess.run([sys.executable, SCRIPT, '--manifest', mpath, '--now', NOW,
                               '--json-out', out] + list(extra),
                              capture_output=True, text=True, cwd=HERE)
        verdicts = None
        if os.path.exists(out):
            verdicts = json.load(open(out, encoding='utf-8'))
        return proc.returncode, proc.stdout, verdicts

    def test_a_stale_input_is_recorded_and_the_run_continues(self):
        self.write('feed.json', {'generated_at_utc': stamp(34.5), 'last_read_at': stamp(34.5)})
        rc, out, v = self.run_guard([{'file': os.path.join(self.dir, 'feed.json'),
                                      'key': 'generated_at_utc', 'max_age_h': 6}], '--record-stale')
        self.assertEqual(rc, 0, out)
        self.assertEqual(v['input_stale_n'], 1)
        self.assertEqual(v['refused_n'], 0)
        self.assertEqual(v['inputs'][0]['decision'], 'input_stale_recorded')
        self.assertIn('RECORDED', out)

    def test_without_the_flag_a_stale_input_still_refuses(self):
        self.write('feed.json', {'generated_at_utc': stamp(34.5), 'last_read_at': stamp(34.5)})
        rc, out, v = self.run_guard([{'file': os.path.join(self.dir, 'feed.json'),
                                      'key': 'generated_at_utc', 'max_age_h': 6}])
        self.assertEqual(rc, 1, out)
        self.assertEqual(v['refused_n'], 1)

    def test_a_missing_file_is_a_write_fault_even_when_recording(self):
        rc, out, v = self.run_guard([{'file': os.path.join(self.dir, 'gone.json'),
                                      'key': 'generated_at_utc', 'max_age_h': 6}], '--record-stale')
        self.assertEqual(rc, 1, out)
        self.assertEqual(v['inputs'][0]['decision'], 'missing')

    def test_no_stamp_is_a_write_fault_even_when_recording(self):
        self.write('nostamp.json', {'something': 1})
        rc, out, v = self.run_guard([{'file': os.path.join(self.dir, 'nostamp.json'),
                                      'key': 'generated_at_utc', 'max_age_h': 6}], '--record-stale')
        self.assertEqual(rc, 1, out)
        self.assertEqual(v['inputs'][0]['decision'], 'no_stamp')

    def test_two_stamps_that_disagree_stop_the_run_even_when_recording(self):
        # a rebuild with no read: generated_at_utc an hour past last_read_at
        self.write('pair.json', {'generated_at_utc': stamp(1.0), 'last_read_at': stamp(2.0)})
        rc, out, v = self.run_guard([{'file': os.path.join(self.dir, 'pair.json'),
                                      'key': 'generated_at_utc', 'max_age_h': 6}], '--record-stale')
        self.assertEqual(rc, 1, out)
        self.assertEqual(v['inputs'][0]['decision'], 'stamp_pair')
        self.assertIn('STAMP PAIR', out)

    def test_two_stamps_that_agree_pass(self):
        self.write('pair.json', {'generated_at_utc': stamp(2.0), 'last_read_at': stamp(2.1)})
        rc, out, v = self.run_guard([{'file': os.path.join(self.dir, 'pair.json'),
                                      'key': 'generated_at_utc', 'max_age_h': 6}], '--record-stale')
        self.assertEqual(rc, 0, out)
        self.assertEqual(v['inputs'][0]['decision'], 'fresh')


if __name__ == '__main__':
    unittest.main()
