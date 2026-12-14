"""The pace counts the live rows the document carries, not a field half of them do not have.

Owner 2026-12-13 (parent 22:42Z): `detailTick` set its own pace from a count of rows whose `status365` was LIVE or HT,
uppercased. Measured at 20:41Z: the served document carried seven LIVE/HT rows, the reads were 31.9 s apart - the pace
of two - and one row sat past the app's 120 s gate. The correct spelling already existed in the same file, in the idle
guard: `status365 || status`, uppercased. Two counts of "live" in one worker is the defect; this test pins one.

The expression under test is taken out of worker/madrid-live.deployed verbatim and run, so it tests the file that
ships. Node is needed for that; without node the test says so instead of passing.
"""
import json
import os
import shutil
import subprocess
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKER = os.path.join(ROOT, 'worker', 'madrid-live.deployed')

HARNESS = r'''
const fs = require('fs');
const src = fs.readFileSync(process.argv[2], 'utf8');
const a = src.indexOf('const __nowMs=Date.now(); let liveN=0, liveAll=0;');
if (a < 0) { console.log(JSON.stringify({error: 'the pace count is not in this shape'})); process.exit(2); }
const aEnd = src.indexOf('st.liveN=liveN; st.liveNAll=liveAll;', a) + 'st.liveN=liveN; st.liveNAll=liveAll;'.length;
const fixed = src.slice(a, aEnd);
const now = Date.now();
const old = now - 3 * 3600e3;
const rows = {
  a: {status365: 'LIVE', lastSeenAt: now}, b: {status365: 'HT', minute_at: now},
  c: {status: 'LIVE', lastSeenAt: now}, d: {status: 'live', minute_at: now}, e: {status: 'HT', lastSeenAt: now},
  f: {status365: 'FT', status: 'LIVE', lastSeenAt: now}, g: {status: 'FT', lastSeenAt: now}, h: null,
  i: {status365: 'LIVE', lastSeenAt: old}, j: {status: 'HT', minute_at: old},
};
const st = {m: rows};
new Function('st', fixed)(st);
let oldN = 0;
for (const m of Object.values(rows)) if (m && (m.status365 === 'LIVE' || m.status365 === 'HT')) oldN++;
console.log(JSON.stringify({counted: st.liveN, all: st.liveNAll, old: oldN,
  published: /live_n:this\.st\.liveN/.test(src) && /live_n_all:this\.st\.liveNAll/.test(src)}));
'''


@unittest.skipUnless(shutil.which('node'), 'node is not installed here, so the shipped block cannot be run')
class ThePaceCountsTheRowsItServes(unittest.TestCase):
    def result(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        h = os.path.join(d, 'h.js')
        open(h, 'w', encoding='utf8').write(HARNESS)
        out = subprocess.run(['node', h, WORKER], capture_output=True, text=True)
        self.assertEqual(0, out.returncode, out.stdout + out.stderr)
        return json.loads(out.stdout.strip().splitlines()[-1])

    def test_a_row_whose_live_state_is_in_status_is_counted(self):
        self.assertEqual(5, self.result()['counted'])

    def test_the_old_count_saw_two_of_the_same_rows(self):
        self.assertEqual(3, self.result()['old'])

    def test_a_live_row_nothing_has_read_for_hours_is_not_in_the_pace(self):
        r = self.result()
        self.assertEqual(5, r['counted'])
        self.assertEqual(7, r['all'], 'live_n_all must still count every row marked live')

    def test_the_number_the_pace_used_is_published(self):
        self.assertTrue(self.result()['published'], 'live_n is not in /debug, so the pace cannot be measured from outside')


if __name__ == '__main__':
    unittest.main()
