// node tests/map_death_is_recorded.test.mjs
//
// 2026-12-17 (parent 06:43 Cairo): /debug said map_started_n 26 · map_done_n 14 · map_died_n 12, and there was no
// way to say where a run stopped, what error it hit, or whether two of the twelve died the same way - because
// map_died_n was Math.max(0, started - done), a subtraction, and `done` is incremented in a finally, so a caught
// error counted as a completed run.
//
// Pinned here, against the shipped payload:
//   1. a step marker is written before every await in the map run;
//   2. the marker is persisted, so it survives the isolate that is cut;
//   3. a marker left behind is counted as one death, and it names the step;
//   4. the catch keeps the last five errors with the step they happened in;
//   5. map_died_n is that counter, and the subtraction is published under its own name with its own rule.
//
// Display only: nothing here asserts anything about what is fetched, what is matched, or how many requests a run
// makes, because this patch changes none of those.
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

function block(src, marker) {
  const start = src.indexOf(marker);
  assert.ok(start >= 0, 'the shipped payload has ' + marker);
  let depth = 0, seen = false;
  for (let k = start; k < src.length; k++) {
    if (src[k] === '{') { depth++; seen = true; }
    else if (src[k] === '}') { depth--; if (seen && depth === 0) return src.slice(start, k + 1); }
  }
  throw new Error('unbalanced braces after ' + marker);
}
const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor;

// 1. a step marker before every await in the map run
{
  const body = block(workerSrc, 'async refreshMap(now){');
  const real = [];
  for (const m of body.matchAll(/await\s+(?!__mapStep)/g)) real.push(m.index);
  assert.ok(real.length >= 5, 'the map run awaits at least five times (' + real.length + ' found)');
  const unmarked = real.filter((i) => !/__mapStep\(this,st,/.test(body.slice(Math.max(0, i - 400), i)));
  assert.equal(unmarked.length, 0, 'every await in the map run is preceded by a step marker; unmarked at ' + unmarked.join(','));
  assert.match(body, /__mapStep\(this,st,'start',now\)/, 'the run marks its own start before the first await');
}

// 2 + 3. the marker is persisted, and a marker left behind is one death that names its step
{
  const stepFn = block(workerSrc, 'async function __mapStep(ctx,st,n,at)');
  const cutFn = block(workerSrc, 'function __mapCut(st,now)');
  const run = new AsyncFunction('return {step:' + stepFn + ',cut:' + cutFn + '}');
  const { step, cut } = await run();

  let saves = 0;
  const ctx = { save: async () => { saves++; } };
  const st = {};
  await step(ctx, st, 'xwalk', 111);
  assert.deepEqual(st.mapStep, { n: 'xwalk', at: 111 }, 'the marker carries the step name and the time');
  assert.equal(saves, 1, 'and it is written to storage, so the isolate being cut does not lose it');

  assert.equal(cut(st, 222), true, 'a marker left behind is a cut');
  assert.equal(st.mapDiedN, 1, 'the death counter moves by one');
  assert.deepEqual(st.mapCut, { step: 'xwalk', at: 111, seen: 222 }, 'and it names the step it stopped in');

  st.mapStep = null;
  assert.equal(cut(st, 333), false, 'a finished run leaves no marker, so it is not counted as a death');
  assert.equal(st.mapDiedN, 1, 'and the counter does not move');

  await step(ctx, st, 'ar_fetch 16/12/2026', 444);
  cut(st, 555);
  assert.equal(st.mapDiedN, 2, 'a second cut in a later run counts twice');
  assert.match(String(st.mapCut.step), /^ar_fetch /, 'and names that run step');
}

// 4. the catch keeps the last five errors with the step they happened in
{
  const catchBlock = block(workerSrc, "catch(e){ st.mapLog=__mapLogShape(st.mapLog); st.err.push({build:BUILD,t:now,ch:'map365'");
  let catchBody = catchBlock.replace(/^catch\(e\)\{/, '');
  catchBody = catchBody.replace(/\}$/, '');
  const mapFail = new Function('return ' + block(workerSrc, 'function __mapFail(st,step,name,err,t0)'))();
  const run = new AsyncFunction('st', 'now', 'BUILD', 'e', '__mapLogShape', '__mapFail', catchBody);
  const st = { mapStep: { n: 'ar_json 16/12/2026', at: 1 }, err: [] };
  for (let k = 0; k < 7; k++) await run(st, 1000 + k, 'b', new Error('boom ' + k), (x) => x, mapFail);
  assert.equal(st.mapErrs.length, 5, 'the array keeps the last five, not an unbounded list');
  assert.equal(st.mapErrs[4].err, 'boom 6', 'the newest error is the last one');
  assert.equal(st.mapErrs[4].step, 'ar_json 16/12/2026', 'each entry names the step it happened in');
  assert.equal(st.mapErrs[4].name, 'run', 'and which kind of work it was');
  assert.equal(typeof st.mapErrs[4].at, 'number', 'and the time');
}

// 5. /debug publishes the counter, and the subtraction under its own name with its own rule
{
  assert.match(workerSrc, /map_died_n:this\.st\.mapDiedN\|\|0/, 'map_died_n is the counter, not the subtraction');
  assert.match(workerSrc, /map_unfinished_n:Math\.max\(0,\(this\.st\.mapStartedN\|\|0\)-\(this\.st\.mapDoneN\|\|0\)\)/, 'the subtraction is published, under a name that says what it is');
  assert.match(workerSrc, /map_unfinished_rule:'[^']*NOT a death count/, 'and it carries the rule that says so');
  assert.match(workerSrc, /map_step:this\.st\.mapStep\|\|null/, 'the current step is published');
  assert.match(workerSrc, /map_cut:this\.st\.mapCut\|\|null/, 'the last cut is published');
  assert.match(workerSrc, /map_errs:this\.st\.mapErrs\|\|\[\]/, 'the last five errors are published');
}

console.log('map death is recorded: %d cases pass', 5);
