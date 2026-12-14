"""The delete guard has to measure the file the run replaces, not the path it happens to write to.

2026-12-10: the lane ran this builder with `--out /tmp/msv.json` and moved the result over the published file
afterwards. The guard read `--out`, found no file there, and measured nothing - so every fall in that lane was
silent, and a 33-match drop would have been moved into place. `--previous` names the file to measure, and a run
that measures nothing says so on stderr instead of reading as a clean rebuild.
"""
import shutil
import atexit
import json
import atexit
import os
import shutil
import tempfile
import write_attempt as wt  # noqa: E402

# the attempt record for a run belongs in a throwaway directory here, not in the repo's health/write_attempts/
wt.ATTEMPT_DIR = tempfile.mkdtemp(prefix='gate_attempts_')
atexit.register(shutil.rmtree, wt.ATTEMPT_DIR, True)
CHILD_ENV = dict(os.environ, MADRID_ATTEMPT_DIR=wt.ATTEMPT_DIR)
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, 'scripts', 'derive_match_satellite.py')
WORKFLOW = os.path.join(ROOT, '.github', 'workflows', 'refresh-stats.yml')


def frequencies():
    return {'schema': 1, 'channels': [{
        'channel_id': 'c1', 'channel_ar': 'سي ١', 'kind': 'tv',
        'satellites': [{'satellite': 'Badr 8', 'position': '26.0E', 'frequency': 12000.0, 'polarity': 'V',
                        'symbol_rate': 27500, 'fec': '3/4', 'system': 'DVB-S2', 'sources': ['a', 'b']}],
    }]}


def match(key):
    return {'match_key': key, 'broadcasts': [{'channel': 'c1', 'channel_id': 'c1'}]}


class TheGuardMeasuresWhatItReplaces(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.freq = os.path.join(self.tmp, 'frequencies.json')
        with open(self.freq, 'w', encoding='utf-8') as fh:
            json.dump(frequencies(), fh, ensure_ascii=False)
        self.matches = os.path.join(self.tmp, 'matches.json')
        with open(self.matches, 'w', encoding='utf-8') as fh:
            json.dump({'matches': [match('k1')]}, fh)
        self.out = os.path.join(self.tmp, 'msv.json')          # the temporary path the lane writes

    def previous(self, n):
        path = os.path.join(self.tmp, 'published.json')
        with open(path, 'w', encoding='utf-8') as fh:
            json.dump({'matches': [match('p%d' % i) for i in range(n)]}, fh)
        return path

    def run_derive(self, *extra):
        return subprocess.run([sys.executable, SCRIPT, '--matches', self.matches, '--frequencies', self.freq,
                               '--out', self.out] + list(extra), capture_output=True, text=True, env=CHILD_ENV)

    def test_a_fall_against_the_published_file_is_refused(self):
        r = self.run_derive('--previous', self.previous(10))
        self.assertEqual(r.returncode, 3, (r.stdout or '') + (r.stderr or ''))
        self.assertIn('a fall of 9', r.stderr)
        self.assertIn('published.json', r.stderr)
        self.assertFalse(os.path.exists(self.out), 'a refused rebuild wrote its output anyway')

    def test_a_fall_inside_the_slack_still_writes(self):
        r = self.run_derive('--previous', self.previous(3))     # 3 -> 1 is a fall of 2, slack is 5
        self.assertEqual(r.returncode, 0, (r.stdout or '') + (r.stderr or ''))
        self.assertTrue(os.path.exists(self.out))

    def test_a_run_that_measures_nothing_says_so_with_the_path(self):
        r = self.run_derive()                                  # no --previous, and --out does not exist yet
        self.assertEqual(r.returncode, 0, (r.stdout or '') + (r.stderr or ''))
        self.assertIn('measured nothing', r.stderr)
        self.assertIn('msv.json', r.stderr)

    def test_the_lane_hands_the_guard_the_published_file(self):
        with open(WORKFLOW, encoding='utf-8') as fh:
            text = fh.read()
        self.assertIn('--out /tmp/msv.json', text)
        self.assertIn('--previous match_satellite_verified.json', text,
                      'the lane writes a temporary path, so the guard has to be told which file it replaces')


if __name__ == '__main__':
    unittest.main()
