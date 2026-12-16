"""The rotation reaches every in-play row, and the freshest ones are the ones left out.

Owner 2026-12-13 (parent 19:52Z): staleness orders the rotation - a row read 20 minutes ago leads, a favourite read 30
seconds ago does not - and the ceiling is twenty.

The block under test is `detailCands(t)`, taken whole out of worker/madrid-live.deployed by
scripts/worker_source_slice.py. Owner 2026-12-16 19:00 (parent): the old harness cut the tail of that method out by an
exact source string and called it with three arguments, which stopped working the moment the method started reading
its own locals (`per`, `liveTop`) and the object's state (`st.dr`): the run died with "st is not defined". A block
that reads its neighbours is cut with them - the whole method runs here, against a stubbed `this`.

Node is needed for that; without node the test says so instead of passing.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import worker_source_slice as S  # noqa: E402

WORKER = os.path.join(ROOT, 'worker', 'madrid-live.deployed')

HARNESS = r'''
const fs = require('fs');
const body = fs.readFileSync(process.argv[2], 'utf8');
const t0 = Date.now();
function state(pairs) {
  const st = { m: {}, fx: [], dr: { step: 0, halted: false }, s365c: {}, tries: {} };
  const dt = { det: {}, fin: {}, tries: {} };
  for (const p of pairs) {
    st.m[p.k] = { status365: 'LIVE', lastSeenAt: p.last };
    dt.det[p.k] = { at: p.last };
    st.fx.push({ key: p.k, ko: p.ko, comp: p.comp || 'x' });
  }
  return { st: st, dt: dt };
}
function run(pairs) {
  const s = state(pairs);
  return new Function('st', 'dt', 't', body)(s.st, s.dt, t0) || [];
}
const K = JSON.parse(process.argv[3]);
const twelve = [];
for (let i = 0; i < 12; i++) {
  twelve.push({ k: K[i], last: t0 - (i === 7 ? 1200000 : 60000 + i * 1000),
                ko: t0 - 3600000, comp: i === 0 ? 'ريال مدريد' : 'x' });
}
const out = run(twelve);
const many = [];
for (let i = 0; i < 25; i++) many.push({ k: K[i], last: t0 - (25 - i) * 10000, ko: t0, comp: 'x' });
const out2 = run(many);
const left = many.filter(r => !out2.find(o => o.k === r.k)).map(r => r.k);
console.log(JSON.stringify({
  twelve_queued: out.length,
  first_is_the_oldest: out.length ? out[0].k : null,
  favourite_position: out.findIndex(r => r.k === K[0]),
  ceiling: out2.length,
  left_out: left,
  oldest_leads_twenty: out2.length ? out2[0].k : null
}));
'''


@unittest.skipUnless(shutil.which('node'), 'node is not installed here, so the shipped block cannot be run')
class TheRotationReachesEveryInPlayRow(unittest.TestCase):
    def keys(self):
        """Real match keys out of the payload's own MAP365: a made-up key is not in the map, and the rotation skips
        every row it cannot resolve to a 365 id - which is why the first version of this harness measured 0 rows."""
        import re
        src = open(WORKER, encoding='utf8').read()
        pairs = re.findall(r"(\d{6,}):'([^']+)'", src)
        self.assertGreater(len(pairs), 30, 'MAP365 has to be readable for this test to mean anything')
        return [k for _id, k in pairs[:30]]

    def body(self):
        """The whole `detailCands` method plus everything it reads, as a runnable function body."""
        src = open(WORKER, encoding='utf8').read()
        method = S.extract_method(src, 'detailCands')
        self.assertIn('live.sort(', method, 'the method has to carry the rotation')
        self.assertIn('liveTop', method, 'the method has to carry the ceiling')
        helpers = S.helpers_for(src, method, supplied=('st', 'dt', 't', 'out', 'this'))
        return (helpers + '\nconst __o = {' + method + '};\n'
                'return __o.detailCands.call({st: st, dt: dt, eligible: function () { return true; }}, t);')

    def result(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        h = os.path.join(d, 'harness.js')
        sliced = os.path.join(d, 'slice.js')
        open(h, 'w', encoding='utf8').write(HARNESS)
        open(sliced, 'w', encoding='utf8').write(self.body())
        out = subprocess.run(['node', h, sliced, json.dumps(self.keys())], capture_output=True, text=True)
        self.assertEqual(0, out.returncode, out.stdout + out.stderr)
        return json.loads(out.stdout.strip().splitlines()[-1])

    def test_all_twelve_in_play_rows_are_queued(self):
        self.assertEqual(12, self.result()['twelve_queued'])

    def test_the_row_read_longest_ago_leads(self):
        r = self.result()
        self.assertEqual(self.keys()[7], r['first_is_the_oldest'])
        self.assertGreater(r['favourite_position'], 0, 'a favourite read a minute ago must not lead a row read 20 min ago')

    def test_the_ceiling_is_twenty_and_the_freshest_are_left_out(self):
        r = self.result()
        self.assertEqual(20, r['ceiling'])
        self.assertEqual(self.keys()[20:25], r['left_out'])
        self.assertEqual(self.keys()[0], r['oldest_leads_twenty'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
