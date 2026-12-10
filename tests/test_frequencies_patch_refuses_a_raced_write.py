"""Two processes write channels_frequencies.json and neither locks, so the patch checks before it writes.

The lane (build_kingofsat_channels.py, cron 23 * * * *) and this patch both read the whole document, change
part of it and write it back. A lane write landing between the patch's read and its write used to be lost in
full: the patch wrote its own snapshot, so every `source_count` the lane derived reverted to the value in that
snapshot, and nothing reported it. The write now re-reads the file at the last moment and refuses instead.

The stamp alone cannot answer the question: a lane that re-annotates the same rows writes a new instant and an
identical body, and refusing that would stop a patch for a write that changed nothing. So the check compares the
body with the write stamps stripped, which is `feed_stamp.body` - the same function the writer uses to decide
whether the content moved.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPT = os.path.join(ROOT, 'scripts', 'apply_frequencies_patch.py')
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import apply_frequencies_patch as afp  # noqa: E402


def a_patch(doc):
    channel = next(c for c in doc['channels'] if (c.get('satellites') or []))
    line = dict(channel['satellites'][0])
    line['frequency'] = int(float(line.get('frequency') or 12015)) + 1
    return {'patch_scope': 'test: one line moved', 'source_registry_stamp': 'test',
            'entries': [{'channel_id': channel['channel_id'], 'satellite_patch': [line]}]}


class ThePatchRefusesToWriteOverAWriterThatWonTheRace(unittest.TestCase):
    def test_a_stamp_that_moved_over_an_identical_body_is_not_a_race(self):
        doc = {'updated_at': '2026-12-10T08:00:00Z', 'generated_at': '2026-12-10T08:00:00Z',
               'channels': [{'channel_id': 'x', 'satellites': [{'frequency': 12015}]}]}
        _stamp, body = afp.fingerprint(doc)
        later = dict(doc, updated_at='2026-12-10T09:00:00Z', generated_at='2026-12-10T09:00:00Z')
        self.assertEqual(afp.fingerprint(later)[1], body, 'the write stamps are not the content')
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'f.json')
            with open(path, 'w', encoding='utf-8') as fh:
                json.dump(later, fh)
            self.assertIsNone(afp.moved_since(path, body))

    def test_a_lane_write_between_the_read_and_the_write_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'channels_frequencies.json')
            shutil.copy(os.path.join(ROOT, 'channels_frequencies.json'), path)
            doc = json.load(open(path, encoding='utf-8'))
            read_stamp, read_body = afp.fingerprint(doc)
            self.assertIsNone(afp.moved_since(path, read_body), 'nothing has written yet')

            # the lane's write: it annotates the same document and saves it with a new instant
            lane = json.load(open(path, encoding='utf-8'))
            lane['updated_at'] = '2026-12-10T09:23:00Z'
            for channel in lane['channels']:
                for line in channel.get('satellites') or []:
                    line['source_count'] = 2
            with open(path, 'w', encoding='utf-8') as fh:
                json.dump(lane, fh, ensure_ascii=False)

            raced = afp.moved_since(path, read_body)
            self.assertIsNotNone(raced, 'a body that moved under the patch must be refused')
            self.assertEqual(raced['updated_at'], '2026-12-10T09:23:00Z')
            self.assertNotEqual(read_stamp, raced['updated_at'])

    def test_an_unreadable_file_is_refused_rather_than_assumed_unchanged(self):
        with tempfile.TemporaryDirectory() as tmp:
            raced = afp.moved_since(os.path.join(tmp, 'absent.json'), 'abc')
            self.assertIsNotNone(raced)
            self.assertTrue(raced['unreadable'])

    def test_the_run_says_who_won(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'channels_frequencies.json')
            shutil.copy(os.path.join(ROOT, 'channels_frequencies.json'), path)
            doc = json.load(open(path, encoding='utf-8'))
            patch_path = os.path.join(tmp, 'patch.json')
            with open(patch_path, 'w', encoding='utf-8') as fh:
                json.dump(a_patch(doc), fh, ensure_ascii=False)
            out = subprocess.run([sys.executable, SCRIPT, '--patch', patch_path, '--file', path, '--write', '--json'],
                                 capture_output=True, text=True, cwd=ROOT)
            self.assertEqual(out.returncode, 0, out.stderr[-2000:])
            written = json.loads(out.stdout)['written']
            self.assertEqual(written['winner'], 'apply_frequencies_patch.py')
            self.assertIn('read_at', written)
            self.assertNotIn('refused', json.loads(out.stdout))


if __name__ == '__main__':
    unittest.main()
