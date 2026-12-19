// Measured 2026-12-19 08:59-09:03Z: alarm_late_ms read -761,043 and -770,493 ms while the lane sat in the idle
// heartbeat (alarm_ms 900000). A negative sample is not an early delivery - it means the alarm was re-armed by
// /start or the self-heal path while st.alarmAt still held a far-future time, so the sampler was comparing now
// against a schedule nothing was following. A counter that publishes that as lateness is worse than no counter:
// it is the number that decides whether the 2 s lane helps the owner's match.
//
// Two changes, both about the same fact (when was the alarm actually asked for):
//   1. the two re-arm paths write st.alarmAt from the value they hand setAlarm;
//   2. a sample taken against a future time is counted as a re-arm and kept out of the delivery number.
import fs from 'node:fs';
import assert from 'node:assert/strict';

const src = fs.readFileSync(new URL('../worker/madrid-live.deployed', import.meta.url), 'utf8');

// 1. both re-arm paths stamp the time they asked for, from the same value setAlarm is handed
assert.ok(src.includes("const __at=Date.now()+500; await this.s.storage.setAlarm(__at); this.st.alarmAt=__at;"),
  '/start must write st.alarmAt from the value it hands setAlarm');
assert.ok(src.includes("const __at=Date.now()+500; await this.s.storage.setAlarm(__at); st.alarmAt=__at;"),
  'the self-heal path must write st.alarmAt from the value it hands setAlarm');
assert.ok(!src.includes('setAlarm(Date.now()+500)'),
  'no re-arm path may call setAlarm with a value it does not also store');

// 2. a future sample is a re-arm, not a delivery
assert.match(src, /if\(__al<0\)\{ st\.alarmRearm=\(st\.alarmRearm\|\|0\)\+1; st\.alarmRearmAt=now; \}/,
  'a negative sample must be counted as a re-arm');
assert.match(src, /else \{ st\.alarmLate=\(Array\.isArray\(st\.alarmLate\)\?st\.alarmLate:\[\]\)\.concat\(\[__al\]\);/,
  'and only a non-negative sample may reach the delivery ring');

// 3. the re-arm is published, so it is visible rather than silently dropped
assert.ok(src.includes('alarm_rearm_n:(this.st.alarmRearm||0)'), '/debug must publish alarm_rearm_n');
assert.ok(src.includes('alarm_rearm_at:'), '/debug must publish when the last re-arm happened');

// 4. and the delivery number still comes from the shipped summary
assert.ok(src.includes('alarm_late_ms:__alarmLateSummary('), '/debug must still publish alarm_late_ms');
const m = src.match(/function __alarmLateSummary\(a,at\)\{[\s\S]*?\n\}\n/);
assert.ok(m, '__alarmLateSummary must still exist');
const { __alarmLateSummary } = new Function(`${m[0]}; return { __alarmLateSummary };`)();
const r = __alarmLateSummary([0, 1, 2], 1797651756217);
assert.deepEqual({ last: r.last, median: r.median, n: r.n }, { last: 2, median: 1, n: 3 },
  'the delivery summary still reads last and median over the ring');

console.log('alarm re-arm: both paths store what they asked for, and a future sample is counted as a re-arm');
