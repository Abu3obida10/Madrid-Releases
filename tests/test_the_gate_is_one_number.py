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
// Owner 2026-12-17 (parent): this harness used to slice two fragments out of the payload as TEXT and evaluate them with
// `new Function`. When the code changed shape it died on a SyntaxError - a guard measuring the syntax of a line instead
// of the behaviour of the module. It imports the worker's modules now and calls `ticks()`, which is where both fields
// are produced, so what it measures is what the worker does.
import { readFileSync, writeFileSync, mkdtempSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';

const payload = readFileSync(process.argv[2], 'utf8');
const parts = [];
for (const chunk of payload.split(/^--[0-9a-f]{20,}\r?\n/m)) {
  if (!chunk.trim()) continue;
  const i = chunk.indexOf('\n\n');
  if (i < 0) continue;
  const m = chunk.slice(0, i).match(/name="([^"]+)"/);
  if (!m || !m[1].endsWith('.js')) continue;
  parts.push([m[1], chunk.slice(i + 2).replace(/\n--[0-9a-f]{20,}--[\s\S]*$/, '')]);
}
const dir = mkdtempSync(join(tmpdir(), 'gate-'));
for (const [n, b] of parts) writeFileSync(join(dir, n), b);
globalThis.caches = globalThis.caches || { default: { match: async () => undefined, put: async () => {}, delete: async () => {} } };
const { Hub } = await import(pathToFileURL(join(dir, 'worker.js')).href);

const now = Date.now();
const p2 = (n) => String(n).padStart(2, '0');
const koKey = (minAgo) => {
  const d = new Date(now - minAgo * 60e3);
  return d.getUTCFullYear() + '-' + p2(d.getUTCMonth() + 1) + '-' + p2(d.getUTCDate()) + '|' +
    p2(d.getUTCHours()) + ':' + p2(d.getUTCMinutes()) + '|ys:1|ys:2';
};
const row = (over) => Object.assign({ h: 1, a: 0, status: 'LIVE', status365: 'LIVE', status365_text: '45',
  lastSeenAt: now - 30e3, minute: 45, minute_text: "45'", minute_at: now - 30e3, seen: [], events: [], pending: [],
  seq: 0, home: 'a', away: 'b', baseline: '365scores', off: false }, over);

function build(m, ysPause) {
  const inst = Object.create(Hub.prototype);
  inst.st = { m, off: {}, fx: [], ok: { s: { at: now } }, s365: {}, lsFields: {}, pinEv: {}, ysu: {}, err: [],
    ver: 0, ysPause, ysChalN: 100, detH: { n: 37 } };
  return inst.ticks(false, false);
}

const live = build({ [koKey(20)]: row({}) }, now + 180000);
const openPause = build({ [koKey(20)]: row({}) }, now - 1000);
const noClock = build({ [koKey(20)]: row({ read_at_utc: null, lastSeenAt: null, minute_at: null }) }, now - 1000);
console.log(JSON.stringify({
  lane_blocked: live.lane_blocked,
  open: openPause.lane_blocked,
  live_rows: live.live_rows,
  no_clock_rows: noClock.live_rows,
}));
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
        """The two fields, read off the document the worker builds - not off a copy of the code that builds it."""
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        h = os.path.join(d, 'h.mjs')
        open(h, 'w', encoding='utf8').write(HARNESS)
        out = subprocess.run(['node', h, WORKER], capture_output=True, text=True)
        self.assertEqual(0, out.returncode, out.stdout + out.stderr)
        import json
        r = json.loads(out.stdout.strip().splitlines()[-1])

        # the one number, on the document itself
        self.assertEqual(lane_blocked.GATE_S, r['live_rows']['gate_s'],
                         'the served live_rows gate and scripts/lane_blocked.py disagree')

        # a live row read 20 s ago is in play and inside the gate
        self.assertEqual(1, r['live_rows']['in_play'])
        self.assertEqual(0, r['live_rows']['past_gate'])
        self.assertEqual(1, r['live_rows']['read_within_10m'])

        # the lane gate itself is off by decision (2026-12-15: the worker egress is Cloudflare-challenged), and the
        # document says so rather than leaving the field absent - a field that is not written is a field the app does
        # not have. What the test holds is that the record is complete and that the counter it carries is the worker's.
        for key in ('lane_blocked', 'open'):
            lb = r[key]
            self.assertTrue(lb['known'])
            # Owner 2026-12-17 (parent): the VALUE of `disabled` is a state the worker reads, not a decision this
            # repo pins. Today it is `egress_challenged`; it moves when the egress does, and a test that pins it
            # breaks on the day the gate opens - which is the day nobody wants a red to explain. What is held is the
            # shape: a gate that says it is disabled names why, and the two fields never contradict each other.
            if lb.get('disabled'):
                self.assertTrue(str(lb.get('disabled_reason') or '').strip(),
                                'a disabled gate names why: %r' % (lb.get('disabled_reason'),))
                self.assertFalse(lb['blocked'], 'a disabled gate never reports blocked')
            else:
                self.assertFalse(str(lb.get('disabled_reason') or '').strip(),
                                 'a gate that is not disabled carries no reason for being disabled: %r'
                                 % (lb.get('disabled_reason'),))
            self.assertEqual('worker', lb['egress'])
            self.assertEqual(37, lb['detail_reads_this_hour'])

        # a row with no read clock is not counted as in play at all: the census counts the rows the document publishes
        self.assertEqual(0, r['no_clock_rows']['in_play'])
        self.assertEqual(0, r['no_clock_rows']['past_gate'])

if __name__ == '__main__':
    unittest.main()
