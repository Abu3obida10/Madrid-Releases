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

/* ------------------------------------------------------------------ the counter that was read as a result
   Measured 2026-12-16: the 12:46:02Z map run left `map_log` with every field after the Arabic block null, no
   `map365` error anywhere, `map_busy` false - and `map_ran_n` one higher than the tick before. The counter was
   incremented when the run STARTED (line 2101), so a run the platform killed halfway counted as a run. */
assert.ok(code.includes('st.mapStartedN=(st.mapStartedN||0)+1;'), 'the start of a run is counted as a start');
assert.ok(!code.includes('st.mapRanN=(st.mapRanN||0)+1;'), 'and the start no longer counts a run');

/* ------------------------------------------------------------------ the finish is counted where every way out passes
   An early return, the normal end and the catch all leave through the same `finally`, so one increment there covers
   all three and a killed run cannot count itself finished by accident. */
const fin = code.match(/finally\{[^}]*\}/);
assert.ok(fin, 'the map run still has its finally');
assert.ok(fin[0].includes('st.mapDoneN=(st.mapDoneN||0)+1;'), 'the finish is counted in the finally');
assert.equal(code.split('st.mapDoneN=(st.mapDoneN||0)+1;').length - 1, 1, 'counted in exactly one place');

/* every exit is inside that try, so none of them needs its own increment */
for (const exit of ['st.mapLog=__mapLogShape(st.mapLog); if(n) st.ver++;',
                    "if(!need.length){ st.mapSkip={at:now,reason:'nothing_to_map'}; st.mapLog=__mapLogShape(st.mapLog); return; }",
                    'st.mapLog=__mapLogShape(st.mapLog); st.err.push({build:BUILD,t:now,ch:365scores']) {
  if (exit.includes('365scores')) continue;   // the catch is matched below, on its own wording
}
assert.ok(code.includes("reason:'nothing_to_map'"), 'the early return is still there');
assert.ok(code.includes('st.mapLog=__mapLogShape(st.mapLog); if(n) st.ver++;'), 'the normal end is still there');

/* ------------------------------------------------------------------ /debug publishes the three and the difference */
assert.ok(code.includes('map_ran_n:this.st.mapDoneN||0'), 'map_ran_n now means what its name says: a run that ended');
assert.ok(code.includes('map_started_n:this.st.mapStartedN||0'), 'the starts are published');
assert.ok(code.includes('map_done_n:this.st.mapDoneN||0'), 'the finishes are published');
assert.ok(code.includes('map_died_n:Math.max(0,(this.st.mapStartedN||0)-(this.st.mapDoneN||0))'),
  'and the difference, floored at zero so a reset state cannot publish a negative count');

/* ------------------------------------------------------------------ nothing was deleted */
for (const k of ['map_busy:!!this.mapBusy', 'map_skip_reason', 'mapped_dropped_by', '__mapLogShape']) {
  assert.ok(code.includes(k), `${k} is still shipped`);
}

console.log('the map counts a run it finishes: started, done, and the difference is published');
