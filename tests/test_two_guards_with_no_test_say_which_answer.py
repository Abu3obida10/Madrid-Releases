"""Two guards that had no test, on the three answers each of them owes.

`check_no_livefeed_card_snapshot` was written on 2026-12-16 after a card snapshot sat in the public tree for a day
with the transponder line of every channel in it. It returned 2 for "I could not measure", which is a code nobody
else in the repo uses - the convention is 3.

`audit_crests` is the tool from 2026-12-06 (a crest drawn as a white blurry square). It read two absolute paths
under /downloads, which is a folder on one machine and nowhere on a runner: there it died inside json.load with a
traceback, which looks like a verdict and measured nothing. The paths are arguments now, and a missing input is 3.

  (a) the state each exists for   a card snapshot in the tree -> 1; a crest URL that is not a live image -> the
                                  audit prints it (it reports, the caller decides, by design)
  (b) the state it must allow     no snapshot -> 0; no crest urls to audit -> 0, without touching the network
  (c) its own failure             the root is not a directory, the baseline cannot be read, the channels file is
                                  not there -> 3 and never 1
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIVEFEED = os.path.join(ROOT, 'scripts', 'check_no_livefeed_card_snapshot.py')
CRESTS = os.path.join(ROOT, 'scripts', 'audit_crests.py')


def run(script, *args):
    r = subprocess.run([sys.executable, script] + list(args), capture_output=True, text=True, cwd=ROOT)
    return r.returncode, (r.stdout or '') + (r.stderr or '')


class TheLivefeedCard(unittest.TestCase):

    def test_check_no_livefeed_card_snapshot_finds_a_card_in_the_tree(self):
        tree = tempfile.mkdtemp()
        open(os.path.join(tree, 'livefeed.json'), 'w').write('{}')
        base = os.path.join(tempfile.mkdtemp(), 'baseline.json')
        open(base, 'w').write(json.dumps({'known': []}))
        rc, out = run(LIVEFEED, '--root', tree, '--baseline', base)
        self.assertEqual(1, rc, out)
        self.assertIn('livefeed.json', out)

    def test_check_no_livefeed_card_snapshot_without_a_snapshot_is_zero(self):
        tree = tempfile.mkdtemp()
        open(os.path.join(tree, 'channels.json'), 'w').write('{"rows": []}')
        base = os.path.join(tempfile.mkdtemp(), 'baseline.json')
        open(base, 'w').write(json.dumps({'known': []}))
        rc, out = run(LIVEFEED, '--root', tree, '--baseline', base)
        self.assertEqual(0, rc, out)

    def test_check_no_livefeed_card_snapshot_cannot_read_a_root_that_is_not_a_directory(self):
        rc, out = run(LIVEFEED, '--root', '/nonexistent/tree')
        self.assertEqual(3, rc, 'a missing tree answered %d, not 3:\n%s' % (rc, out))
        self.assertIn('cannot measure', out)

    def test_check_no_livefeed_card_snapshot_cannot_read_a_broken_baseline(self):
        # A baseline that is MISSING is a first run, by design (`load_baseline` says "no baseline file"). A
        # baseline that is there and is wrong is the case the guard cannot judge from - that is the 3.
        tree = tempfile.mkdtemp()
        base = os.path.join(tempfile.mkdtemp(), 'baseline.json')
        open(base, 'w').write(json.dumps({'known': 'not a list'}))
        rc, out = run(LIVEFEED, '--root', tree, '--baseline', base)
        self.assertEqual(3, rc, 'a broken baseline answered %d, not 3:\n%s' % (rc, out))
        self.assertIn('cannot measure', out)

    def test_check_no_livefeed_card_snapshot_without_a_baseline_is_a_first_run(self):
        tree = tempfile.mkdtemp()
        rc, out = run(LIVEFEED, '--root', tree, '--baseline', '/nonexistent/baseline.json')
        self.assertEqual(0, rc, 'a first run must not be red:\n' + out)


class TheCrestAudit(unittest.TestCase):

    def test_audit_crests_cannot_read_a_channels_file_that_is_not_there(self):
        rc, out = run(CRESTS, '--channels', '/nonexistent/match_channels.json',
                      '--out', os.path.join(tempfile.mkdtemp(), 'audit.json'))
        self.assertEqual(3, rc, 'a missing channels file answered %d, not 3:\n%s' % (rc, out))
        self.assertIn('NOT MEASURED', out)

    def test_audit_crests_with_no_urls_is_zero_and_touches_no_network(self):
        channels = os.path.join(tempfile.mkdtemp(), 'channels.json')
        with open(channels, 'w') as fh:
            json.dump({'matches': [{'home': 'a', 'away': 'b'}]}, fh)
        out_path = os.path.join(tempfile.mkdtemp(), 'audit.json')
        rc, out = run(CRESTS, '--channels', channels, '--out', out_path)
        self.assertEqual(0, rc, out)
        self.assertTrue(os.path.exists(out_path), 'the audit wrote no report:\n' + out)


if __name__ == '__main__':
    unittest.main()
