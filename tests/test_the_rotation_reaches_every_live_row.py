"""The rotation reaches every in-play row, oldest read first.

Owner 2026-12-13 (parent 19:52Z): the rotation took the six matches it liked best - a favourite first, then the one
nearest its own whistle - and never more than six in a cycle. Measured at 18:09Z with ten in-play rows: four of them
450 s to 760 s old, every one of them outside the six, while a favourite read 30 s earlier held a slot. A row that is
fresh does not need the slot; a row that is 12 minutes old does. The order is staleness first and the ceiling is 20,
which at the worker's 10 s detail pace is 120 s per row - the app's own gate.

The block under test is taken out of worker/madrid-live.deployed verbatim and run, so this tests the file that ships
and not a copy of it. Node is needed for that; without node the test says so instead of passing.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKER = os.path.join(ROOT, 'worker', 'madrid-live.deployed')

HARNESS = r'''
const fs = require('fs');
const src = fs.readFileSync(process.argv[2], 'utf8');
const start = src.indexOf(process.argv[3]);
if (start < 0) { console.log(JSON.stringify({error: 'block not found'})); process.exit(2); }
const end = src.indexOf('out.push(c); }', start) + 'out.push(c); }'.length;
const block = src.slice(start, end);
const t0 = Date.now();
function run(live) { const out = []; new Function('live', 'out', 't', block)(live, out, t0); return out; }
const rows = [];
for (let i = 0; i < 12; i++) rows.push({k: 'm' + i, last: t0 - (i === 7 ? 1200000 : 60000 + i * 1000), fav: i === 0 ? 1 : 0, ko: t0 - 3600000});
const out = run(rows);
const many = [];
for (let i = 0; i < 25; i++) many.push({k: 'x' + i, last: t0 - (25 - i) * 10000, fav: 0, ko: t0});
const out2 = run(many);
const left = many.filter(r => !out2.find(o => o.k === r.k)).map(r => r.k);
console.log(JSON.stringify({
  twelve_queued: out.length,
  first_is_the_oldest: out.length ? out[0].k : null,
  favourite_position: out.findIndex(r => r.k === 'm0'),
  ceiling: out2.length,
  left_out: left,
  oldest_leads_twenty: out2.length ? out2[0].k : null
}));
'''


@unittest.skipUnless(shutil.which('node'), 'node is not installed here, so the shipped block cannot be run')
class TheRotationReachesEveryInPlayRow(unittest.TestCase):
    def result(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        h = os.path.join(d, 'harness.js')
        open(h, 'w', encoding='utf8').write(HARNESS)
        out = subprocess.run(['node', h, WORKER, '    live.sort((a,b)=>((a.last||0)-(b.last||0))'],
                             capture_output=True, text=True)
        self.assertEqual(0, out.returncode, out.stdout + out.stderr)
        return json.loads(out.stdout.strip().splitlines()[-1])

    def test_all_twelve_in_play_rows_are_queued(self):
        self.assertEqual(12, self.result()['twelve_queued'])

    def test_the_row_read_longest_ago_leads(self):
        r = self.result()
        self.assertEqual('m7', r['first_is_the_oldest'])
        self.assertGreater(r['favourite_position'], 0, 'a favourite read a minute ago must not lead a row read 20 min ago')

    def test_the_ceiling_is_twenty_and_the_freshest_are_left_out(self):
        r = self.result()
        self.assertEqual(20, r['ceiling'])
        self.assertEqual(['x20', 'x21', 'x22', 'x23', 'x24'], r['left_out'])
        self.assertEqual('x0', r['oldest_leads_twenty'])


if __name__ == '__main__':
    unittest.main()
