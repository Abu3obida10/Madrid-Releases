"""A clock inside the body is not a change, and the file must not carry a new one for nothing.

`patch_applied.applied_at` is the instant the patch was applied, and it sits inside the body the writer compares.
Measured 2026-12-10 on `test_a_patch_that_changes_nothing_keeps_the_stamps_where_they_were`: that test passed when
two runs landed inside the same second and failed when the clock ticked between them, so the flake was one run in
twenty and no single green run proved anything.

The cause was not the clock. `feed_stamp.save_feed` writes the file on every call, not only when the content it
compares moved, so the new instant landed on disk even on a run that reported `changed: false` - and the restore
that was meant to put the old block back read the file afterwards, when it already carried the new one.

This test does not depend on the clock at all: it writes a sentinel instant into the file between two runs. The
sentinel is invisible to the comparison (the block is excluded from it by design), so the second run must report
`changed: false` and must leave the sentinel exactly where it was.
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
SENTINEL = '2001-02-03T04:05:06Z'


def a_patch(doc):
    channel = next(c for c in doc['channels'] if (c.get('satellites') or []))
    line = dict(channel['satellites'][0])
    line['frequency'] = int(float(line.get('frequency') or 12015)) + 1
    return {'patch_scope': 'test: one line moved', 'source_registry_stamp': 'test',
            'entries': [{'channel_id': channel['channel_id'], 'satellite_patch': [line]}]}


class TheAppliedInstantIsNotAClock(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.path = os.path.join(self.tmp, 'channels_frequencies.json')
        shutil.copy(os.path.join(ROOT, 'channels_frequencies.json'), self.path)
        self.doc = json.load(open(self.path, encoding='utf-8'))
        self.patch = a_patch(self.doc)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _run(self):
        path = os.path.join(self.tmp, 'patch.json')
        with open(path, 'w', encoding='utf-8') as fh:
            json.dump(self.patch, fh, ensure_ascii=False)
        out = subprocess.run([sys.executable, SCRIPT, '--patch', path, '--file', self.path,
                              '--write', '--json'], capture_output=True, text=True, cwd=ROOT)
        self.assertEqual(out.returncode, 0, out.stderr[-2000:])
        return json.loads(out.stdout)

    def _put_sentinel(self):
        doc = json.load(open(self.path, encoding='utf-8'))
        self.assertIn('patch_applied', doc, 'the first run wrote no patch_applied block')
        doc['patch_applied']['applied_at'] = SENTINEL
        with open(self.path, 'w', encoding='utf-8') as fh:
            json.dump(doc, fh, ensure_ascii=False)

    def test_a_second_run_that_changes_nothing_keeps_the_instant_the_first_one_wrote(self):
        self._run()
        self._put_sentinel()
        result = self._run()
        after = json.load(open(self.path, encoding='utf-8'))
        self.assertFalse(result['written']['changed'], 'the second run reported a change it did not make')
        self.assertEqual(after['patch_applied']['applied_at'], SENTINEL,
                         'a run that changed nothing moved the instant the last real change wrote')

    def test_the_sentinel_survives_a_run_that_does_change_something(self):
        # the other direction: a real change must write its own instant over the sentinel, or the field would
        # stop recording anything at all
        self._run()
        self._put_sentinel()
        doc = json.load(open(self.path, encoding='utf-8'))
        line = doc['channels'][0]['satellites'][0]
        line['frequency'] = int(float(line.get('frequency') or 12015)) + 7
        with open(self.path, 'w', encoding='utf-8') as fh:
            json.dump(doc, fh, ensure_ascii=False)
        self.patch = a_patch(json.load(open(self.path, encoding='utf-8')))
        result = self._run()
        after = json.load(open(self.path, encoding='utf-8'))
        self.assertTrue(result['written']['changed'])
        self.assertNotEqual(after['patch_applied']['applied_at'], SENTINEL)


if __name__ == '__main__':
    unittest.main()
