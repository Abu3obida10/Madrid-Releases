"""One gate number, one writer of the two facts that use it.

Owner 2026-12-13 (parent 20:11Z): the app reads the document the worker serves, so a field the worker does not write
is a field the app does not have. The worker now writes `lane_blocked` and `live_rows` itself, from the pause and the
counter it already holds, and the repo writers stamp nothing - one definition, not two copies that drift.

What this test protects:
  * the worker's LANE_GATE_S and scripts/lane_blocked.py's GATE_S are the same number. If one moves and the other
    does not, the screen and the workflow decide freshness differently, which is the defect this whole day was about;
  * the worker's fields are present in the document it builds, and behave (a running pause blocks, an expired one
    does not, a row with no read clock is past the gate);
  * no Python writer puts the fields on the served document any more.
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKER = os.path.join(ROOT, 'worker', 'madrid-live.deployed')
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import lane_blocked  # noqa: E402

HARNESS = r'''
const fs = require('fs');
const src = fs.readFileSync(process.argv[2], 'utf8');
const i1 = src.indexOf('lane_blocked:{known:true');
const i2 = src.indexOf('live_rows:(()=>');
if (i1 < 0 || i2 < 0) { console.log(JSON.stringify({error: 'fields not found'})); process.exit(2); }
const end2 = src.indexOf('})(),', i2) + '})(),'.length;
const b1 = src.slice(i1, src.indexOf('live_rows:', i1)).replace(/,\s*$/, '');
const b2 = src.slice(i2, end2).replace(/,$/, '');
const gate = Number(/const LANE_GATE_S=(\d+);/.exec(src)[1]);
const build = new Function('ms', 'now', 'LANE_GATE_S', 'return {' + b1 + ',' + b2 + '};');
const now = Date.now();
const rows = {};
for (let i = 0; i < 10; i++) rows['k' + i] = {status: 'LIVE', read_at_utc: new Date(now - (i < 4 ? 400000 : 20000)).toISOString()};
rows['ft'] = {status: 'FT', read_at_utc: new Date(now - 9999999).toISOString()};
rows['noread'] = {status: 'HT'};
const blocked = build.call({st: {ysPause: now + 180000, ysChalN: 100, detH: {n: 37}}}, rows, now, gate);
const open = build.call({st: {ysPause: now - 1000, ysChalN: 3, detH: {}}}, rows, now, gate);
console.log(JSON.stringify({gate, blocked: blocked.lane_blocked, live_rows: blocked.live_rows, open: open.lane_blocked}));
'''


class TheGateIsOneNumber(unittest.TestCase):
    def test_the_worker_and_python_agree_on_the_gate(self):
        src = open(WORKER, encoding='utf8', newline='').read()
        m = re.search(r'const LANE_GATE_S=(\d+);', src)
        self.assertIsNotNone(m, 'the worker carries no LANE_GATE_S')
        self.assertEqual(lane_blocked.GATE_S, int(m.group(1)),
                         'the worker says %s and scripts/lane_blocked.py says %s' % (m.group(1), lane_blocked.GATE_S))

    def test_the_worker_is_the_only_writer_of_the_two_fields(self):
        for name in ('live_from_lane.py', 'live_job.py'):
            src = open(os.path.join(ROOT, 'scripts', name), encoding='utf8').read()
            self.assertNotIn('lane_blocked.stamp_into(', src,
                             '%s writes lane_blocked/live_rows on the served document, and so does the worker' % name)

    @unittest.skipUnless(shutil.which('node'), 'node is not installed here, so the worker block cannot be run')
    def test_the_fields_run_the_way_the_gate_says(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        h = os.path.join(d, 'h.js')
        open(h, 'w', encoding='utf8').write(HARNESS)
        out = subprocess.run(['node', h, WORKER], capture_output=True, text=True)
        self.assertEqual(0, out.returncode, out.stdout + out.stderr)
        import json
        r = json.loads(out.stdout.strip().splitlines()[-1])
        self.assertTrue(r['blocked']['blocked'])
        self.assertTrue(re.match(r'^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$', r['blocked']['until_utc'] or ''))
        self.assertEqual(100, r['blocked']['challenges'])
        self.assertEqual(37, r['blocked']['detail_reads_this_hour'])
        self.assertEqual('worker', r['blocked']['egress'])
        self.assertEqual(11, r['live_rows']['in_play'])
        self.assertEqual(5, r['live_rows']['past_gate'])     # four old rows + the one with no read clock
        self.assertEqual(r['gate'], r['live_rows']['gate_s'])
        self.assertFalse(r['open']['blocked'])
        self.assertIsNone(r['open']['until_utc'])


if __name__ == '__main__':
    unittest.main()
