"""A row nobody has read is unread, not stale - the rule the parent set on 2026-12-14 04:14 Cairo.

"Read and old" and "never read" are two different problems with two different answers. Measured on the served
live_ticks at 02:14Z: 2026-12-14|02:07|ys:7807|ys:6578 carried `read_at_utc: null` and `score_read_age_s: null` -
and `read_stale: true` with `stale_source: "stale_guard"`, beside its own `stale: false`. Three fields about one row
disagreeing, and a log line that called a `delayed` row a "live row unread for over 30 min" when it had never been
read at all.

The payload's own doctrine already said this for the kickoff band: "a row with NO read stamp is not evidence of a
dead feed". This is the same rule for the read band, named once in __readState.
"""
import json
import os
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
const fn = block('function __readState(');
if (!fn) { console.log(JSON.stringify({error: 'the read state is not in this source'})); process.exit(2); }
const maxM = Number((/const LIVE_READ_MAX_MIN\s*=\s*([0-9]+);/.exec(src) || [])[1] || 30);
const readState = new Function('MAX', fn + '; return __readState;')(maxM);
const out = {max: maxM};
out.never = readState(null, maxM);
out.old = readState(maxM + 10, maxM);
out.fresh = readState(5, maxM);
out.exactly_at = readState(maxM, maxM);
console.log(JSON.stringify(out));
'''


@unittest.skipUnless(shutil.which('node'), 'node is not installed here, so the shipped block cannot be run')
class ANeverReadRowIsNotStale(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.src = pending_worker.source()
        d = tempfile.mkdtemp()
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

    def test_a_row_nobody_read_says_unread_and_says_no_age(self):
        self.assertEqual({'read_stale': None, 'unread': True, 'stale_source': 'no_read_yet'}, self.r['never'])

    def test_a_row_read_and_old_says_stale(self):
        self.assertEqual({'read_stale': True, 'unread': False, 'stale_source': 'stale_guard'}, self.r['old'])

    def test_a_row_read_inside_the_window_says_nothing(self):
        self.assertIsNone(self.r['fresh'])

    def test_the_window_is_the_one_constant(self):
        self.assertEqual(30, self.r['max'])
        self.assertEqual(True, self.r['exactly_at']['read_stale'], 'at the window the row is old, not fresh')

    def test_the_log_line_does_not_call_a_never_read_row_over_thirty_minutes(self):
        self.assertNotIn('live row unread for over', self.src)
        self.assertIn('never read', self.src)
        self.assertIn('read over ', self.src)

    def test_the_log_line_names_the_rows_own_status(self):
        self.assertIn("+' '+String(__r.status||'?')+' @'", self.src)


if __name__ == '__main__':
    unittest.main()
