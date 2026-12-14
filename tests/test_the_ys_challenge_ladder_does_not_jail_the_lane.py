"""A Cloudflare challenge pauses the ys page check for minutes, not for half a day, and never freezes a row.

Owner 2026-12-14 (parent 01:43 Cairo): at 23:31:41Z challenge #164 set a 12 h pause that ran to 11:31Z - across the
whole of the next morning's first live window - because the challenge branch used a flat 12 h whenever no tracked
fixture was inside its window. The parent replaced it with a ladder: 30 s, 1, 2, 4, 8 minutes, capped at 8, and only
a 200 resets it. The risk is recorded in the payload rather than argued with: asking again from the same egress IP is
what keeps the bot layer classifying it.

Two things this test also pins, because they are what the pause must NOT do:
  - it must not freeze a row or write `delayed`: `ysPause` is read only inside the ys verification function, and the
    score path never reads it (checked here against the functions that decide a published row's status);
  - the field that carries it must say what it is. `lane_blocked` read from `ysPause` told the document a lane was
    blocked while the scores were moving; `ys_verify_blocked` says which check is waiting.

The source is the committed payload with everything in worker/pending/ applied, so this describes the worker as it
will be once the pending stack ships.
"""
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest

from tests import pending_worker

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

HARNESS = r'''
const fs = require('fs');
const src = fs.readFileSync(process.argv[2], 'utf8');
function block(startMarker) {
  const i = src.indexOf(startMarker);
  if (i < 0) return null;
  let d = 0;
  for (let k = src.indexOf('{', i); k < src.length; k++) {
    if (src[k] === '{') d++;
    else if (src[k] === '}') { d--; if (d === 0) return src.slice(i, k + 1); }
  }
  return null;
}
const m = /const _chalLadder=\[([0-9e.,\s]+)\]/.exec(src);
if (!m) { console.log(JSON.stringify({error: 'the challenge ladder is not in this source'})); process.exit(2); }
const ladder = new Function('return [' + m[1] + '];')();
const waits = [1, 2, 3, 4, 5, 6, 7].map(step => ladder[Math.min(step - 1, ladder.length - 1)] / 1000);
const out = {waits, ladder_s: ladder.map(x => x / 1000)};
const eff = block('function __effStatus(');
const retire = block('function __retireUnknown(');
out.status_path_reads_ysPause = [eff, retire].map(b => b === null ? 'missing' : /ysPause/.test(b));
const chalStart = src.indexOf('const _chalLive=!!st.active;');
const chalEnd = chalStart < 0 ? -1 : src.indexOf('return;', chalStart);
out.challenge_branch = chalStart < 0 ? true : /12\*3600e3/.test(src.slice(chalStart, chalEnd));
console.log(JSON.stringify(out));
'''


@unittest.skipUnless(shutil.which('node'), 'node is not installed here, so the shipped block cannot be run')
class TheChallengeLadder(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.src = pending_worker.source()
        d = tempfile.mkdtemp()
        cls.addClassCleanup(shutil.rmtree, d, ignore_errors=True)
        h = os.path.join(d, 'h.js')
        with open(h, 'w', encoding='utf8') as fh:
            fh.write(HARNESS)
        src_file = os.path.join(d, 'worker.deployed')
        with open(src_file, 'w', encoding='utf8') as fh:
            fh.write(cls.src)
        out = subprocess.run(['node', h, src_file], capture_output=True, text=True)
        if out.returncode != 0:
            raise AssertionError(out.stdout + out.stderr)
        cls.r = json.loads(out.stdout.strip().splitlines()[-1])

    def test_the_waits_are_the_ones_the_parent_set(self):
        self.assertEqual([30, 60, 120, 240, 480], self.r['ladder_s'])

    def test_the_ladder_caps_at_eight_minutes(self):
        self.assertEqual([30, 60, 120, 240, 480, 480, 480], self.r['waits'])

    def test_no_twelve_hour_pause_is_left_in_the_payload(self):
        self.assertFalse(self.r['challenge_branch'], 'a 12 h pause is still in the source')

    def test_a_200_resets_the_ladder(self):
        self.assertIn('st.ysChalStep=0;', self.src)

    def test_the_score_path_never_reads_the_pause(self):
        self.assertEqual([False, False], self.r['status_path_reads_ysPause'])

    def test_the_field_says_which_check_is_waiting(self):
        self.assertIn('ys_verify_blocked', self.src)
        self.assertIn('lane_blocked', self.src)
        self.assertIn('this is the ysscores page check, not the score lane', self.src)


if __name__ == '__main__':
    unittest.main()
