import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';

const here = path.dirname(new URL(import.meta.url).pathname);
const payload = fs.readFileSync(path.join(here, '..', 'worker', 'madrid-live.deployed'), 'utf8');

function workerSource(src) {
  for (const p of src.split(/^--[0-9a-f]{16,}(?:--)?$/m)) {
    if (/name="worker\.js"/.test(p)) { const i = p.indexOf('\n\n'); return i < 0 ? p : p.slice(i + 2); }
  }
  return src;
}
const code = workerSource(payload);

for (const f of ['map_age_s:', 'map_ran_n:', 'map_busy:', 'map_skip_reason:', 'map_skip_at:'])
  assert.ok(code.includes(f), `the shipped payload publishes ${f.slice(0, -1)}`);

/* the guard, exactly as shipped, from the first line of refreshMap to the line that starts the work */
const start = code.indexOf('async refreshMap(now){');
assert.ok(start >= 0, 'refreshMap is in the payload');
const from = code.indexOf('const st=this.st;', start);
const to = code.indexOf('st.mapSkip=null;', from) + 'st.mapSkip=null;'.length;
assert.ok(from > start && to > from, 'the guard block is readable');
const guard = code.slice(from, to);

function run(now, st, busy) {
  const fn = new Function('now', `const self=this; ${guard}; return 'ran';`);
  let out;
  try { out = fn.call({ mapBusy: busy, st }, now); } catch (e) { out = 'threw: ' + e.message; }
  return out;
}

/* 1. the interval has not elapsed: it says so, and no run is counted */
{
  const st = { mapAt: 1000, mapLog: { t: '2026-12-16T09:44:27.699Z' } };
  assert.equal(run(1000 + 600e3, st, false), undefined, 'it returns before the interval');
  assert.equal(st.mapSkip.reason, 'too_soon', 'and names the interval, not nothing');
  assert.equal(st.mapRanN, undefined, 'a skipped call is not a run');
  assert.equal(st.mapBusy, undefined, 'and it does not claim the flag');
}
/* 2. a run is already in flight: it says that instead */
{
  const st = { mapAt: 0 };
  assert.equal(run(3600e3, st, true), undefined);
  assert.equal(st.mapSkip.reason, 'busy', 'busy is its own name, not the interval');
  assert.equal(st.mapRanN, undefined);
}
/* 3. it runs: the counter moves, the skip is cleared, the flag is taken */
{
  const st = { mapAt: 0, mapSkip: { at: 5, reason: 'busy' } };
  const self = { mapBusy: false, st };
  const fn = new Function('now', `const self=this; ${guard}; return 'ran';`);
  assert.equal(fn.call(self, 3600e3), 'ran');
  assert.equal(self.mapBusy, true, 'it takes the flag');
  assert.equal(st.mapAt, 3600e3, 'and stamps the run');
  // 2026-12-16 (owner via main, 14:49 Cairo): this used to assert `mapRanN === 1` here, and that assertion pinned
  // the defect the 12:46:02Z run exposed - a run the platform killed halfway counted as a run. The start is
  // counted as a start now, and a finish is counted where every way out passes (the finally).
  assert.equal(st.mapStartedN, 1, 'a run is counted when it starts');
  assert.equal(st.mapRanN, undefined, 'and starting is not finishing');
  assert.equal(st.mapSkip, null, 'and the previous skip is cleared, so a stale reason cannot outlive the run');
}

/* 4. the third early return names itself too */
assert.match(code, /if\(!need\.length\)\{ st\.mapSkip=\{at:now,reason:'nothing_to_map'\}/,
  'the empty-cycle return says nothing_to_map rather than leaving the last reason standing');

/* 5. the reason on /debug is derived, so "never called" is a state and not a guess */
assert.match(code, /return 'not_called';/, 'the published reason falls back to not_called');
assert.match(code, /k\.at>=\(isFinite\(t\)\?t:0\)\)\?k\.reason:'not_called'/, 'only when nothing skipped after the last run');

console.log('a guard that returns says which condition turned it back');
