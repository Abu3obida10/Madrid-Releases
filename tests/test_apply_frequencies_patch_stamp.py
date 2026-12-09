"""The frequencies patch path is a writer, so it moves the stamp when the content moves.

Owner 2026-12-09 (parent): `apply_frequencies_patch.py` wrote the file itself and set `updated_at` only, so
`generated_at` stood still while the content moved. The XTRA 1 patch on 2026-12-07 did exactly that, and the
published file carried a `generated_at` older than its own content until the gate reported it as a frozen stamp.
The write now goes through `feed_stamp.save_feed`, which moves every write stamp the file carries - and only when
the body changed, which is the second test here: a patch applied twice must not move the stamps the second time.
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


def a_patch(doc):
    channel = next(c for c in doc['channels'] if (c.get('satellites') or []))
    line = dict(channel['satellites'][0])
    line['frequency'] = int(float(line.get('frequency') or 12015)) + 1
    return {'patch_scope': 'test: one line moved', 'source_registry_stamp': 'test',
            'entries': [{'channel_id': channel['channel_id'], 'satellite_patch': [line]}]}


class TheFrequenciesPatchMovesTheStamp(unittest.TestCase):
    def _run(self, tmp, patch):
        path = os.path.join(tmp, 'patch.json')
        with open(path, 'w', encoding='utf-8') as fh:
            json.dump(patch, fh, ensure_ascii=False)
        out = subprocess.run([sys.executable, SCRIPT, '--patch', path, '--file', os.path.join(tmp, 'channels_frequencies.json'),
                              '--write', '--json'], capture_output=True, text=True, cwd=ROOT)
        self.assertEqual(out.returncode, 0, out.stderr[-2000:])
        return json.loads(out.stdout)

    def test_a_patch_that_changes_a_line_moves_every_stamp_the_file_carries(self):
        with tempfile.TemporaryDirectory() as tmp:
            shutil.copy(os.path.join(ROOT, 'channels_frequencies.json'), os.path.join(tmp, 'channels_frequencies.json'))
            before = json.load(open(os.path.join(tmp, 'channels_frequencies.json'), encoding='utf-8'))
            result = self._run(tmp, a_patch(before))
            after = json.load(open(os.path.join(tmp, 'channels_frequencies.json'), encoding='utf-8'))
            self.assertTrue(result['written']['changed'])
            self.assertNotEqual(after['generated_at'], before['generated_at'])
            self.assertNotEqual(after['updated_at'], before['updated_at'])

    def test_a_patch_that_changes_nothing_keeps_the_stamps_where_they_were(self):
        with tempfile.TemporaryDirectory() as tmp:
            shutil.copy(os.path.join(ROOT, 'channels_frequencies.json'), os.path.join(tmp, 'channels_frequencies.json'))
            patch = a_patch(json.load(open(os.path.join(tmp, 'channels_frequencies.json'), encoding='utf-8')))
            self._run(tmp, patch)
            once = json.load(open(os.path.join(tmp, 'channels_frequencies.json'), encoding='utf-8'))
            result = self._run(tmp, patch)
            twice = json.load(open(os.path.join(tmp, 'channels_frequencies.json'), encoding='utf-8'))
            self.assertFalse(result['written']['changed'])
            self.assertEqual(twice['generated_at'], once['generated_at'])
            self.assertEqual(twice['updated_at'], once['updated_at'])
