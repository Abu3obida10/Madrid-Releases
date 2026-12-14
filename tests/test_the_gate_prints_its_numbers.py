"""A verdict without its numbers is a sign, not a gate.

`feed gate: NOT OK` was the whole output of the verdict line. The count that decided it lived in health.json, and the
number people quoted in commit messages was whatever the last dispatch had written - measured once at 238 while the
run in the tree said 249. So the line carries `blocking=N reasons=M`, the reasons are printed apart from the ones that
merely report, and the last line says which run produced them.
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


def run(tmp):
    args = ['--dir', tmp, '--health', os.path.join(tmp, 'health', 'health.json'),
            '--baseline', os.path.join(tmp, 'health', 'baseline.json'),
            '--history', os.path.join(tmp, 'health', 'history.json'), '--no-http']
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        V.main(args)
    return buf.getvalue()


class TheGatePrintsItsNumbers(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        with open(os.path.join(self.tmp, 'match_channels.json'), 'w', encoding='utf-8') as f:
            # A key the app cannot split is blocking, so the run has at least one.
            json.dump({'matches': [{'match_key': 'not-a-key'}]}, f)

    def test_the_verdict_line_carries_the_counts(self):
        out = run(self.tmp)
        verdict = [l for l in out.splitlines() if l.startswith('feed gate:')]
        self.assertEqual(len(verdict), 1)
        self.assertIn('blocking=', verdict[0])
        self.assertIn('reasons=', verdict[0])

    def test_the_numbers_say_which_run_produced_them(self):
        out = run(self.tmp)
        self.assertTrue([l for l in out.splitlines() if l.strip().startswith('numbers: computed by this run at')])

    def test_blocking_and_reported_are_printed_apart(self):
        out = run(self.tmp)
        self.assertIn('blocking (', out)
        self.assertNotIn('  ! %s' % 'feed gate', out)

    def test_the_counts_on_the_line_are_the_counts_in_the_file(self):
        out = run(self.tmp)
        with open(os.path.join(self.tmp, 'health', 'health.json'), encoding='utf-8') as f:
            h = json.load(f)
        verdict = [l for l in out.splitlines() if l.startswith('feed gate:')][0]
        self.assertIn('blocking=%d' % h['summary']['blocking'], verdict)
        self.assertIn('reasons=%d' % len(h['reason_fields']), verdict)


if __name__ == '__main__':
    unittest.main()
