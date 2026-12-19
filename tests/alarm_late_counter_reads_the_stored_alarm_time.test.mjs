// The alarm's own lateness. Measured 2026-12-19 02:01:18Z-03:30:00Z: 51 cycles started 17,870-211,735 ms apart
// against a 10,000 ms target and a 17,000 ms limit, the request budget sat at 18.5% of its cap the whole time, and
// the tick body took 696 ms on average - so nothing in the worker said whether Cloudflare delivered the alarm late
// or the tick came back early. This counter answers it with a number, from two values the worker already has:
// st.alarmAt (when the alarm was asked for) and now (when the handler started).
//
// Counter only. It must not move setAlarm, the budget, or any read. And it must count alarms only: runTick also
// runs on the app's own poll, and a tick the app asked for is not a delivery - counting it would make the number lie.
import fs from 'node:fs';
import assert from 'node:assert/strict';

const src = fs.readFileSync(new URL('../worker/madrid-live.deployed', import.meta.url), 'utf8');

// 1. the time the alarm was asked for is stored, from the same __delay that setAlarm is handed
assert.match(
  src,
  /st\.alarmMs=Math\.round\(__delay-Date\.now\(\)\); st\.favLive=__favLive; st\.alarmAt=__delay;/,
  'the alarm time must be stored next to alarmMs, from the same __delay',
);

// 2. the sample is taken at the top of runTick, gated on the source being the alarm, before the running gate
assert.match(src, /if\(__src==='alarm'&&typeof st\.alarmAt==='number'&&st\.alarmAt>0\)\{ const __al=now-st\.alarmAt;/,
  'the sample must be taken only for __src===\'alarm\', measuring now against st.alarmAt');
const tick = src.match(/async runTick\(__src\)\{([\s\S]*?)\n    try\{ await this\.dispatchDue/);
assert.ok(tick, 'runTick must still open with dispatchDue');
assert.ok(tick[1].includes('__al=now-st.alarmAt'), 'the sample must be taken before the running gate');

// 3. the alarm entry point is still the one that says so
assert.match(src, /async alarm\(\)\{ return this\.runTick\('alarm'\); \}/,
  'alarm() must be the only caller that passes __src=alarm');

// 4. it is published by name, so the number is read from the route and not inferred
assert.ok(src.includes('alarm_late_ms:__alarmLateSummary('), '/debug must publish alarm_late_ms');

// 5. the shipped summary runs, rather than being described
const m = src.match(/function __alarmLateSummary\(a,at\)\{[\s\S]*?\n\}\n/);
assert.ok(m, '__alarmLateSummary must exist in the payload');
const { __alarmLateSummary } = new Function(`${m[0]}; return { __alarmLateSummary };`)();

let r = __alarmLateSummary(undefined, null);
assert.deepEqual({ last: r.last, median: r.median, n: r.n }, { last: null, median: null, n: 0 },
  'no samples reads null, not zero: a counter nothing has written must not look like an on-time alarm');

r = __alarmLateSummary([0, 0, 0, 0, 0], 1797651756217);
assert.deepEqual({ last: r.last, median: r.median, n: r.n }, { last: 0, median: 0, n: 5 },
  'five on-time deliveries read 0 - the case that closes the question must be visible as 0');
assert.equal(r.at, new Date(1797651756217).toISOString(), 'the summary says when it was taken');

r = __alarmLateSummary([100, 2, 60, 8], null);
assert.deepEqual({ last: r.last, median: r.median, n: r.n }, { last: 8, median: 34, n: 4 },
  'last is the newest sample and median is the middle of the sorted ones, so one 100 s outlier cannot move it');

r = __alarmLateSummary(Array.from({ length: 25 }, (_, i) => i), null);
assert.equal(r.n, 20, 'only the last 20 samples are kept');
assert.equal(r.last, 24, 'and last is the newest of those');

console.log('alarm late: runTick measures now-st.alarmAt for __src=alarm and /debug publishes last+median over 20');
