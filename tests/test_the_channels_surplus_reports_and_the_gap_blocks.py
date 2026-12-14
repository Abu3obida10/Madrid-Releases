"""A surplus row is not a defect, and a missing row is.

`channels_key_outside_the_centre` asked one question about two different things. The channels file carries fixtures the
centre does not - rows outside the 34 competitions, rows for days the centre has not built - and that surplus is
structural; it was also 217 of the 249 the gate blocked on, 87% of the number standing between the tree and a publish.
Meanwhile the direction that is a defect went unasked: a key the centre publishes that the channels file does not
carry, where the centre says there is a fixture and the lane that feeds it has nothing.

So the check splits. The surplus is reported by name and says `channel-only`; the gap blocks and names the keys. Both
directions are seeded here, because a check that only ever runs in one direction is how this one got its first
question wrong. Measured on the served pair at 151fc1b9f: 217 channel-only, 1 gap.

The other half of the file: `health.json` carried `commit: null` whenever the run was not handed a sha, and a null
reads as a field nobody filled. Absent is now `unknown`, said out loud, because a count that cannot name its tree is
half a count - the commit message quoted 238 while the run in the tree said 249.
"""
import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
from feed_gate import validate_feeds as V  # noqa: E402

A = '2026-12-14|15:00|ys:585662|ys:103017'
B = '2026-12-14|17:00|ys:101918|ys:101916'
C = '2026-12-15|18:00|ys:6585|ys:1068865'


def write(tmp, name, doc):
    with open(os.path.join(tmp, name), 'w', encoding='utf-8') as f:
        json.dump(doc, f, ensure_ascii=False)


def run(tmp, commit=None):
    args = ['--dir', tmp, '--health', os.path.join(tmp, 'health', 'health.json'),
            '--baseline', os.path.join(tmp, 'health', 'baseline.json'),
            '--history', os.path.join(tmp, 'health', 'history.json'), '--no-http']
    if commit is not None:
        args += ['--commit', commit]
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        V.main(args)
    with open(os.path.join(tmp, 'health', 'health.json'), encoding='utf-8') as f:
        return json.load(f)


def entries(health, check):
    """health.json's reason_fields, which is where a count has to be to be read: it is built from the errors and it is
    what the verdict prints. A warning lives in `files[name].warnings` and nowhere a report reads it."""
    return [e for e in (health.get('reason_fields') or []) if e.get('check') == check]


class TheSurplusReports(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        write(self.tmp, 'match_center.json', {'matches': [{'match_key': A}, {'match_key': B}]})
        # A and B are the centre's; C is a row the channels file carries for a day the centre has not built.
        write(self.tmp, 'match_channels.json', {'matches': [{'match_key': A}, {'match_key': B}, {'match_key': C}]})

    def test_the_surplus_is_named_in_the_reasons(self):
        h = run(self.tmp)
        got = entries(h, 'channels_key_outside_the_centre')
        self.assertEqual(len(got), 1, got)
        self.assertEqual(got[0].get('count'), 1)
        self.assertIn('channel-only', got[0]['detail'])
        self.assertIn(C, got[0]['detail'])

    def test_the_surplus_does_not_block(self):
        h = run(self.tmp)
        got = entries(h, 'channels_key_outside_the_centre')[0]
        self.assertFalse(got['blocking'])
        self.assertNotIn('channels_key_outside_the_centre', V.FAILING_CHECKS)
        self.assertIn('channels_key_outside_the_centre', V.REPORTING_CHECKS)

    def test_a_full_match_has_no_gap_and_no_surplus(self):
        write(self.tmp, 'match_channels.json', {'matches': [{'match_key': A}, {'match_key': B}]})
        h = run(self.tmp)
        self.assertEqual(entries(h, 'channels_key_outside_the_centre'), [])
        self.assertEqual(entries(h, 'centre_key_missing_from_channels'), [])


class TheGapBlocks(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        write(self.tmp, 'match_center.json', {'matches': [{'match_key': A}, {'match_key': B}]})
        # B is the centre's and the channels file does not carry it.
        write(self.tmp, 'match_channels.json', {'matches': [{'match_key': A}]})

    def test_the_gap_is_an_error_that_names_the_key(self):
        h = run(self.tmp)
        got = entries(h, 'centre_key_missing_from_channels')
        self.assertEqual(len(got), 1, got)
        self.assertEqual(got[0].get('count'), 1)
        self.assertTrue(got[0]['blocking'])
        self.assertIn(B, got[0]['detail'])

    def test_the_gap_is_in_the_blocking_set(self):
        self.assertIn('centre_key_missing_from_channels', V.FAILING_CHECKS)
        self.assertTrue(V.is_blocking('centre_key_missing_from_channels'))

    def test_the_gap_moves_the_blocking_number(self):
        h = run(self.tmp)
        self.assertGreaterEqual(h['summary']['blocking'], 1)


class TheCommitIsNeverNull(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        write(self.tmp, 'match_center.json', {'matches': [{'match_key': A}]})
        write(self.tmp, 'match_channels.json', {'matches': [{'match_key': A}]})

    def test_absent_is_unknown_not_null(self):
        h = run(self.tmp)
        self.assertIn('commit', h)
        self.assertIsNotNone(h['commit'])
        self.assertEqual(h['commit'], 'unknown')

    def test_given_is_what_was_given(self):
        h = run(self.tmp, commit='151fc1b9f')
        self.assertEqual(h['commit'], '151fc1b9f')


if __name__ == '__main__':
    unittest.main()
