// Owner 2026-12-14 (parent 22:39 Cairo): GitHub is not running this repo's cron - 44 cron workflows, zero schedule
// events in the last 30 runs of the whole repo - so the worker dispatches the live lanes itself. The two rules that
// decide what happens are pure functions in the payload; this test takes them out of the payload itself, so a rule
// that changes shape fails here rather than at 3am.
import fs from 'node:fs';
import assert from 'node:assert/strict';
import test from 'node:test';

const src = fs.readFileSync(new URL('../worker/madrid-live.deployed', import.meta.url), 'utf8');

function grab(name) {
  const start = src.indexOf('function ' + name + '(');
  assert.ok(start > 0, name + ' is not in the shipped payload');
  let depth = 0, i = src.indexOf('{', start);
  for (let j = i; j < src.length; j++) {
    if (src[j] === '{') depth++;
    else if (src[j] === '}') { depth--; if (depth === 0) return src.slice(start, j + 1); }
  }
  throw new Error(name + ' does not close');
}

const PLAN = [
  { wf: 'live-lane-mirror', every: 60 },
  { wf: 'refresh-centre', every: 180 },
];
const due = new Function(grab('__dspDue') + ' return __dspDue;')();
const stale = new Function(grab('__dspStale') + ' return __dspStale;')();

test('a lane never dispatched is due', () => {
  assert.deepEqual(due(1_000_000, {}, PLAN).map(p => p.wf), ['live-lane-mirror', 'refresh-centre']);
});

test('a lane dispatched inside its own cadence is not due, one past it is', () => {
  const now = 10_000_000;
  const state = { 'live-lane-mirror': { at: now - 59_000 }, 'refresh-centre': { at: now - 181_000 } };
  assert.deepEqual(due(now, state, PLAN).map(p => p.wf), ['refresh-centre']);
});

test('a lane with no successful dispatch for three cadences is quiet, and is named', () => {
  const now = 10_000_000;
  const state = {
    'live-lane-mirror': { at: now - 5_000, ok_at: now - 100_000 },   // 100 s < 180 s
    'refresh-centre': { at: now - 5_000, ok_at: now - 700_000 },      // 700 s > 540 s
  };
  const q = stale(now, state, PLAN);
  assert.equal(q.length, 1);
  assert.equal(q[0].wf, 'refresh-centre');
  assert.equal(q[0].age_s, 700);
  assert.equal(q[0].every_s, 180);
});

test('a lane that has never succeeded is quiet from the start, not silently healthy', () => {
  const q = stale(10_000_000, {}, PLAN);
  assert.deepEqual(q.map(x => x.wf), ['live-lane-mirror', 'refresh-centre']);
});
