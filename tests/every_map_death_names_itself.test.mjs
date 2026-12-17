// node tests/every_map_death_names_itself.test.mjs
//
// 2026-12-17 (parent 09:46 Cairo): the map run at 07:35 died 0.643 s in, after three parses, with map_errs EMPTY
// and no trace anywhere else either - Workers Logs carries HTTP request lines only, and the 24 hour Metrics show
// no exceededCpu and no canceled outcome. A run that dies silently is worse than one that throws, because the run
// after it has no way to know. So the worker becomes its own witness:
//   1. the step marker is written before the step, and the last step name survives the marker being cleared;
//   2. every parse has its own catch recording {step, name, err, at, ms};
//   3. a run that leaves no map_end died - the end record is written in the finally and saved there, so a run that
//      never reached its finally has none, and the next run counts it.
//
// Pinned here, against the shipped payload:
//   1. a parse failure records its step, its name, the message, the time and how long it took;
//   2. a finished run writes map_end done; a thrown run writes error; an early return writes aborted;
//   3. the end record is saved, so it survives the isolate;
//   4. a run with no end is counted by the next run, with the step it died on;
//   5. /debug publishes the end state, the last step and the no-end count.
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
const mapFail = new Function('return ' + block(workerSrc, 'function __mapFail(st,step,name,err,t0)'))();

// 1. a parse failure records step, name, message, time and duration
{
  const st = {};
  const before = Date.now();
  mapFail(st, 'ar_json 18/12/2026', 'ar_json', new Error('Unexpected end of JSON input'), before - 40);
  const e = st.mapErrs[0];
  assert.equal(st.mapErrs.length, 1, 'the failure is recorded');
  assert.equal(e.step, 'ar_json 18/12/2026', 'it names the step');
  assert.equal(e.name, 'ar_json', 'and the kind of work');
  assert.equal(e.err, 'Unexpected end of JSON input', 'and the message');
  assert.ok(e.at >= before, 'and the time');
  assert.ok(typeof e.ms === 'number' && e.ms >= 40, 'and how long the parse had been running; got ' + e.ms);
  for (let k = 0; k < 7; k++) mapFail(st, 's' + k, 'run', 'boom ' + k, null);
  assert.equal(st.mapErrs.length, 5, 'the array keeps the last five');
  assert.equal(st.mapErrs[4].step, 's6', 'and the newest is last');
  assert.equal(st.mapErrs[4].ms, null, 'an entry with no start time publishes no duration rather than zero');
}

// 2 + 3. the finally writes the end record and saves it
const finallyBody = block(workerSrc, 'finally{ this.mapBusy=false; st.mapDoneN=(st.mapDoneN||0)+1;')
  .replace(/^finally\{/, '').replace(/\}$/, '');
/* the finally now raises the end_save marker through __mapStep before its own write. This stub keeps that marker
   behaviour (so the ordering is exercised for real) without its storage write, which is not what this case counts. */
const mapStepStub = async (ctx, st, n, at) => { st.mapStep = { n, at }; st.mapLastStep = n; if (st.mapRun) st.mapRun.step = n; };
const runFinally = new AsyncFunction('st', '__mapStep', finallyBody);

async function endState(mapRun) {
  const st = { mapRun, mapDoneN: 0, mapStep: { n: 'xwalk', at: 1 } };
  const fake = { mapBusy: true, saves: 0, seen: [], async save() { this.saves++; this.seen.push(st.mapStep ? st.mapStep.n : null); } };
  await runFinally.call(fake, st, mapStepStub);
  return { st, fake };
}
{
  const done = await endState({ n: 7, at: 100, end: null, step: 'ar_json 18/12/2026', reason: null });
  assert.equal(done.st.mapEnd.state, 'done', 'a run that reached its finally is done');
  assert.equal(done.st.mapEnd.step, 'ar_json 18/12/2026', 'and the record carries the last step');
  assert.equal(done.st.mapEnd.n, 7, 'and which run it was');
  assert.equal(done.st.mapStep, null, 'and the marker is cleared');
  assert.equal(done.fake.saves, 1, 'and the end record is saved, so it survives the isolate');

  const err = await endState({ n: 8, at: 200, end: 'error', step: 'scores_json 18/12/2026', reason: null });
  assert.equal(err.st.mapEnd.state, 'error', 'a thrown run is recorded as error, not done');

  const abort = await endState({ n: 9, at: 300, end: 'aborted', step: 'start', reason: 'nothing_to_map' });
  assert.equal(abort.st.mapEnd.state, 'aborted', 'an early return is aborted');
  assert.equal(abort.st.mapEnd.reason, 'nothing_to_map', 'and says why it turned back');
}

// 4. a run with no end is counted by the next run, with the step it died on
{
  const start = workerSrc.indexOf('if(st.mapRun && st.mapRun.end==null)');
  const tail = 'st.mapRun={n:st.mapStartedN,at:now,end:null,step:null,reason:null};';
  const end = workerSrc.indexOf(tail, start) + tail.length;
  assert.ok(start >= 0 && end > start, 'the shipped payload opens a run record at the start of a run');
  const openRun = new Function('st', 'now', workerSrc.slice(start, end));

  const st = { mapStartedN: 6, mapRun: { n: 5, at: 1000, end: null, step: 'ar_json 18/12/2026' } };
  openRun(st, 2000);
  assert.equal(st.mapNoEndN, 1, 'a previous run with no end is counted');
  assert.equal(st.mapNoEnd.step, 'ar_json 18/12/2026', 'and the count names the step it died on');
  assert.equal(st.mapNoEnd.n, 5, 'and which run it was');
  assert.equal(st.mapRun.end, null, 'and the new run is open');
  assert.equal(st.mapRun.n, 6, 'numbered');

  openRun(st, 3000);
  assert.equal(st.mapNoEndN, 2, 'the open run from before is now the one with no end');
}

// 5. the write that persists the end record also persists the cleared marker
//    measured on the 08:05 run: it ended done, and /debug still read map_step {n: 'end_save'}, because the marker was
//    cleared after the write instead of before it. The next run would have called __mapCut on a finished run and
//    counted a death that never happened.
{
  const { fake } = await endState({ n: 10, at: 400, end: null, step: 'ar_json 18/12/2026', reason: null });
  assert.ok(fake.seen.length >= 1, 'the finally writes at least once');
  assert.equal(fake.seen[fake.seen.length - 1], null,
    'the last write carries the cleared marker, so storage does not keep end_save and the next run does not read it as a cut; last write saw ' + JSON.stringify(fake.seen));
}

// 6. /debug publishes the end state, the last step and the no-end count
{
  assert.match(workerSrc, /map_last_end_state:\(this\.st\.mapEnd&&this\.st\.mapEnd\.state\)\|\|null/, 'the end state is published');
  assert.match(workerSrc, /map_last_step:this\.st\.mapLastStep\|\|null/, 'the last step is published');
  assert.match(workerSrc, /map_no_end_n:\(this\.st\.mapNoEndN\|\|0\)/, 'and how many runs left no end record');
  assert.match(workerSrc, /st\.mapLastStep=n;/, 'the last step survives the marker being cleared');
}

console.log('every map death names itself: %d cases pass', 6);
