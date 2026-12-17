// node tests/map_work_survives_the_alarm.test.mjs
//
// 2026-12-17 (parent 07:36 Cairo): the map run was the only call in the alarm that was neither awaited nor handed
// to waitUntil - `this.refreshMap(Date.now()).catch(()=>{});`. The runtime cancels work still attached to a handler
// that has returned, so the run was cut mid-await: the finally never ran, map_done_n never moved, map_step stayed
// behind, and the empty catch made sure nothing said so.
//
// Measured on this account 2026-12-17 before writing this: Workers Free (dashboard: "You're on Workers Free"),
// Observability disabled (so there are no Worker Logs to read at all), and the Metrics tab's "Errors by outcome"
// reads {Uncaught exception 60, Client disconnected 2} with no exceededCpu entry. So the deaths were never an
// exception and never a CPU kill - they were cancellation, which is exactly what leaves no outcome behind.
//
// Pinned here, against the shipped payload:
//   1. the map run is handed to the DurableObjectState's waitUntil, not fired into the void;
//   2. `this.s` really is that state object;
//   3. the swallowing catch is gone;
//   4. when the run throws, the error is recorded with its step, the marker is cleared, the busy flag is released,
//      and the state is saved;
//   5. when the run succeeds, none of that happens - the handler leaves no trace on a healthy run.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const path = process.env.PAYLOAD || new URL('../worker/madrid-live.deployed', import.meta.url);
const payload = readFileSync(path, 'utf8');

function parts(text) {
  const out = [];
  for (const chunk of text.split(/^--[0-9a-f]{20,}\r?\n/m)) {
    if (!chunk.trim()) continue;
    const i = chunk.indexOf('\n\n');
    if (i < 0) continue;
    const m = chunk.slice(0, i).match(/name="([^"]+)"/);
    if (!m || !m[1].endsWith('.js')) continue;
    out.push([m[1], chunk.slice(i + 2).replace(/\n--[0-9a-f]{20,}--[\s\S]*$/, '')]);
  }
  return out;
}

const ps = parts(payload);
const workerSrc = (ps.find(([n]) => n === 'worker.js') || [])[1];
assert.ok(workerSrc, 'the payload carries the worker module');

// 1 + 2. the run is handed to the state's waitUntil, and this.s is that state
{
  assert.match(workerSrc, /this\.s\.waitUntil\(this\.refreshMap\(Date\.now\(\)\)/, 'the map run is handed to waitUntil instead of being fired and forgotten');
  assert.match(workerSrc, /constructor\(state,env\)\{this\.s=state;/, 'this.s is the DurableObjectState, so waitUntil is on the object the map is handed to');
}

// 3. the map call no longer swallows its failure (the module's other empty catch, in scheduled, is not this one)
{
  const at = workerSrc.indexOf('this.s.waitUntil(this.refreshMap(Date.now())');
  assert.ok(at >= 0, 'the map call is present');
  const slice = workerSrc.slice(at, at + 700);
  assert.ok(!/\.catch\(\(\)=>\{\}\)/.test(slice), 'the map call no longer swallows its failure in an empty catch');
  assert.match(slice, /st\.mapErrs=\[\.\.\.\(st\.mapErrs\|\|\[\]\)\.slice\(-4\)/, 'the catch records the failure instead');
}

// pull the whole statement out of the payload and run it, so the test exercises the shipped text and not a copy
function statement(src, marker) {
  const start = src.indexOf(marker);
  assert.ok(start >= 0, 'the shipped payload has ' + marker);
  let depth = 0, seen = false;
  for (let k = start; k < src.length; k++) {
    if (src[k] === '(') { depth++; seen = true; }
    else if (src[k] === ')') { depth--; if (seen && depth === 0) return src.slice(start, k + 1) + ';'; }
  }
  throw new Error('unbalanced parens after ' + marker);
}
const stmt = statement(workerSrc, 'this.s.waitUntil(this.refreshMap(Date.now())');

function makeRun(st) {
  const inner = new Function('st', 'return async function(){ ' + stmt + ' }')(st);
  return inner;
}

// 4. a run that throws is recorded, cleared and saved
{
  const st = { mapStep: { n: 'ar_json 18/12/2026', at: 1797485647880 }, mapErrs: [] };
  const fake = {
    st,
    mapBusy: true,
    saves: 0,
    async save() { this.saves++; },
    refreshMap() { return Promise.reject(new Error('boom')); },
    s: { pending: null, waitUntil(p) { this.pending = p; return p; } },
  };
  await makeRun(st).call(fake);
  assert.ok(fake.s.pending, 'the promise was handed to waitUntil, so it survives the handler returning');
  await fake.s.pending;

  assert.equal(st.mapErrs.length, 1, 'the error is recorded instead of swallowed');
  assert.equal(st.mapErrs[0].step, 'ar_json 18/12/2026', 'and it names the step the run was on');
  assert.equal(st.mapErrs[0].err, 'boom', 'and carries the message');
  assert.equal(typeof st.mapErrs[0].at, 'number', 'and the time');
  assert.equal(st.mapStep, null, 'the marker is cleared, so the next run does not read this as a cut');
  assert.equal(fake.mapBusy, false, 'the busy flag is released, so the next run is not skipped');
  assert.equal(fake.saves, 1, 'and the cleared state is written');
}

// 5. a run that succeeds leaves nothing behind
{
  const st = { mapStep: { n: 'xwalk', at: 1 }, mapErrs: [] };
  const fake = {
    st,
    mapBusy: true,
    saves: 0,
    async save() { this.saves++; },
    refreshMap() { return Promise.resolve('ok'); },
    s: { pending: null, waitUntil(p) { this.pending = p; return p; } },
  };
  await makeRun(st).call(fake);
  await fake.s.pending;

  assert.equal(st.mapErrs.length, 0, 'a healthy run records no error');
  assert.equal(fake.saves, 0, 'and does not write through the error path');
  assert.deepEqual(st.mapStep, { n: 'xwalk', at: 1 }, 'and does not touch the marker it never set');
  assert.equal(fake.mapBusy, true, 'and does not touch the busy flag the run owns');
}

console.log('map work survives the alarm: %d cases pass', 5);
