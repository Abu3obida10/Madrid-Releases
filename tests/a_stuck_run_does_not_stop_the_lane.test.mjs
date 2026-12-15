// node tests/a_stuck_run_does_not_stop_the_lane.test.mjs
// 2026-12-15 (parent 21:29 Cairo). Measured on /debug at 19:29:25Z:
//   refresh-centre    decision "held", held 4, busy [{n: 3498, status: "in_progress"}], last ok 18:58:15Z
//   live-lane-mirror  decision "held", held 8, busy [{n: 4169, status: "in_progress"}], last ok 17:25:21Z
// The centre had not been written since 18:28:40Z and the mirror had not dispatched successfully for two hours,
// because a run reported `in_progress` was believed for ever. A run older than any job timeout is dead, not busy.
//
// Rules held here:
//   1. a live run carries its own age, from its start or its creation;
//   2. twenty minutes of in_progress is stuck (the longest job timeout is 15, plus margin), and the lane is
//      dispatched anyway with the run named;
//   3. a young run still holds the lane, and the hold is written into `err` with the run number, its age and the
//      number of times it has held - not only into the dispatch block nobody reads;
//   4. an unknown busy state does not decide anything.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const path = process.env.PAYLOAD || new URL('../worker/madrid-live.deployed', import.meta.url);
const payload = readFileSync(path, 'utf8');

function fn(name) {
  let start = payload.indexOf('function ' + name + '(');
  assert.ok(start >= 0, 'the shipped payload has ' + name);
  // keep the `async` keyword: __laneBusy awaits, and a function extracted without it will not parse
  if (payload.slice(Math.max(0, start - 6), start) === 'async ') start -= 6;
  let depth = 0;
  for (let k = payload.indexOf('{', start); k < payload.length; k++) {
    if (payload[k] === '{') depth++;
    else if (payload[k] === '}') { depth--; if (depth === 0) return payload.slice(start, k + 1); }
  }
  throw new Error('unbalanced braces in ' + name);
}
function decl(name) {
  const m = payload.match(new RegExp('(?:const|let|var)\\s+' + name + '\\s*=\\s*([^;\\n]+);'));
  assert.ok(m, 'the shipped payload declares ' + name);
  return m[1];
}

const threshold = 'const DSP_STUCK_MIN=' + decl('DSP_STUCK_MIN') + ';';
const syncShipped = [threshold, fn('__dspStuck')].join('\n');
const { __dspStuck } = new Function(syncShipped + '\nreturn {__dspStuck};')();
const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor;
const asyncShipped = [threshold, fn('__dspStuck'), fn('__laneBusy')].join('\n');

// 1. the threshold is the parent's twenty minutes
assert.equal(20, new Function(threshold + '\nreturn DSP_STUCK_MIN;')());

// 2. the measured case is stuck, and a young run is not
assert.equal(__dspStuck({ known: true, live: [{ n: 3498, status: 'in_progress', age_min: 61 }] }), true,
  'run #3498, in progress for an hour, is stuck');
assert.equal(__dspStuck({ known: true, live: [{ n: 4169, status: 'in_progress', age_min: 120 }] }), true);
assert.equal(__dspStuck({ known: true, live: [{ n: 1, status: 'in_progress', age_min: 2 }] }), false,
  'a run two minutes in is working, and holds the lane');
assert.equal(__dspStuck({ known: true, live: [{ n: 1, status: 'in_progress', age_min: 19 }] }), false,
  'nineteen minutes is inside the limit');
assert.equal(__dspStuck({ known: true, live: [{ n: 1, status: 'in_progress', age_min: 21 }] }), true,
  'twenty-one is outside it');
assert.equal(__dspStuck({ known: true, live: [{ n: 1, status: 'queued', age_min: 30 }] }), true,
  'a queued run nobody started is stuck too');
assert.equal(__dspStuck({ known: true, live: [{ n: 1, status: 'in_progress', age_min: null }] }), false,
  'a run with no age is not declared stuck on a guess');
assert.equal(__dspStuck({ known: true, live: [] }), false, 'nothing in flight is not stuck');
assert.equal(__dspStuck({ known: false, live: [] }), false, 'an unknown busy state decides nothing');

// 3. the age comes off the run, from the response
const runs = {
  workflow_runs: [
    { run_number: 3498, status: 'in_progress', created_at: new Date(Date.now() - 61 * 60000).toISOString(), run_started_at: new Date(Date.now() - 61 * 60000).toISOString() },
    { run_number: 3497, status: 'completed', conclusion: 'success', created_at: new Date(Date.now() - 90 * 60000).toISOString() },
  ],
};
const runBusy = new AsyncFunction('fetch', '__ghHeaders', 'DSP_REPO', 'wf', asyncShipped + '\nreturn __laneBusy(wf);');
const busy = await runBusy(async () => ({ status: 200, json: async () => runs }), () => ({}), 'Abu3obida10/Madrid-Releases', 'refresh-centre');
assert.equal(busy.known, true);
assert.equal(busy.live.length, 1, 'only the live run is listed');
assert.equal(busy.live[0].n, 3498);
assert.equal(busy.live[0].age_min, 61, 'the age is read from the run itself');
assert.equal(__dspStuck(busy), true, 'so the measured case is decided as stuck');

// 4. the decision writes both outcomes down by name
assert.ok(payload.includes("decision:'held',busy:busy.live.length"), 'the hold is still recorded');
assert.ok(payload.includes("p.wf+' held '+rec.held+' time(s): run #'"), 'the hold reaches err with the count and the run');
assert.ok(payload.includes("stuck_run_older_than_timeout"), 'the stuck dispatch is recorded by name');
assert.ok(payload.includes("p.wf+' dispatched past a stuck run: #'"), 'and says which run it went past');

console.log('a stuck run no longer stops its lane');
