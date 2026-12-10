"""The frequencies patch path is a writer, so it moves the stamp when the content moves.

`apply_frequencies_patch.py` wrote the file itself and set `updated_at` only, so
`generated_at` stood still while the content moved. The XTRA 1 patch on 2026-12-07 did exactly that, and the
published file carried a `generated_at` older than its own content until the gate reported it as a frozen stamp.
The write now goes through `feed_stamp.save_feed`, which moves every write stamp the file carries - and only when
the body changed, which is the second test here: a patch applied twice must not move the stamps the second time.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPT = os.path.join(ROOT, 'scripts', 'apply_frequencies_patch.py')

# The stamps the run starts from, written into the temp copy before the patch is applied. Pinning them is what
# makes the question answerable: "when the content moves, does the writer move the stamp it carries?" has the
# same answer at any hour, while comparing against whatever the published file happened to carry at that moment
# answers a question about the clock. A stamp that is already an instant is a stamp, not a marker collision, so
# the expected result is the same plain ISO instant in both fields.
PIN = '2000-01-01T00:00:00Z'
ISO = re.compile(r'^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ(#\w{8})?$')


def pin_stamps(path):
    """Write PIN into every write stamp the temp copy carries, so the run starts from a known value."""
    doc = json.load(open(path, encoding='utf-8'))
    for field in ('generated_at', 'updated_at'):
        if field in doc:
            doc[field] = PIN
    with open(path, 'w', encoding='utf-8') as fh:
        json.dump(doc, fh, ensure_ascii=False)
    return doc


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
            before = pin_stamps(os.path.join(tmp, 'channels_frequencies.json'))
            result = self._run(tmp, a_patch(before))
            after = json.load(open(os.path.join(tmp, 'channels_frequencies.json'), encoding='utf-8'))
            self.assertTrue(result['written']['changed'])
            self.assertNotEqual(after['generated_at'], PIN)
            self.assertNotEqual(after['updated_at'], PIN)
            self.assertEqual(after['generated_at'], after['updated_at'], 'one clock, one value')
            self.assertRegex(after['generated_at'], ISO)

    def test_a_patch_that_changes_nothing_keeps_the_stamps_where_they_were(self):
        with tempfile.TemporaryDirectory() as tmp:
            shutil.copy(os.path.join(ROOT, 'channels_frequencies.json'), os.path.join(tmp, 'channels_frequencies.json'))
            patch = a_patch(pin_stamps(os.path.join(tmp, 'channels_frequencies.json')))
            self._run(tmp, patch)
            once = json.load(open(os.path.join(tmp, 'channels_frequencies.json'), encoding='utf-8'))
            result = self._run(tmp, patch)
            twice = json.load(open(os.path.join(tmp, 'channels_frequencies.json'), encoding='utf-8'))
            self.assertFalse(result['written']['changed'])
            self.assertEqual(twice['generated_at'], once['generated_at'])
            self.assertEqual(twice['updated_at'], once['updated_at'])
            # 2026-12-10: the reason this test used to fail in a full run and pass alone. `patch_applied.applied_at`
            # is a clock inside the body save_feed compares, so the second run always looked like a change and the
            # test passed only when both runs landed inside the same second. The block the last real change wrote
            # stays put when nothing moved.
            self.assertEqual(twice['patch_applied'], once['patch_applied'])
