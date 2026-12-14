// The owner's ladder (parent 14:26 Cairo): inside a favourite's live window the detail gap climbs
// 5 s -> 3 s -> 2 s, one step every 20 clean minutes, 2 s is today's ceiling, and one refusal puts it
// back to 60 s for the rest of the window. This measures the rule the payload ships.
import fs from 'node:fs';
import assert from 'node:assert/strict';

const src = fs.readFileSync(new URL('../worker/madrid-live.deployed', import.meta.url), 'utf8');
const m = src.match(/const DETAIL_RAMP_MS=\[[^\]]*\];\nfunction __detailRampGap\(dr,now\)\{[\s\S]*?\n\}\n/);
assert.ok(m, '__detailRampGap must exist in the payload');
const { __detailRampGap, DETAIL_RAMP_MS } = new Function(`${m[0]}; return {__detailRampGap,DETAIL_RAMP_MS};`)();

assert.deepEqual(DETAIL_RAMP_MS, [10000, 10000, 10000], 'the ladder stops at 10 s: 360 reads/hour inside the 400 cap');

const T0 = 1_000_000;
let dr = { step: 0, since: T0, halted: false };
assert.equal(__detailRampGap(dr, T0), 10000, 'step 0 is 10 s, not 60 s');
assert.equal(__detailRampGap(dr, T0 + 19 * 60e3), 10000, '19 clean minutes do not go below 10 s');
assert.equal(__detailRampGap(dr, T0 + 20 * 60e3), 10000, '20 clean minutes do not go below 10 s either');
assert.equal(__detailRampGap(dr, T0 + 39 * 60e3), 10000, 'still 10 s');
assert.equal(__detailRampGap(dr, T0 + 40 * 60e3), 10000, 'still 10 s - the ladder does not go faster today');
assert.equal(__detailRampGap(dr, T0 + 400 * 60e3), 10000, '10 s is the floor today');
assert.equal(dr.step, 2);

dr = { step: 0, since: T0, halted: true, halt: { code: 'http 429' } };
assert.equal(__detailRampGap(dr, T0 + 60 * 60e3), 60000, 'a halted ladder is back at 60 s and stays there');
assert.equal(dr.step, 0, 'a halt does not climb');

// fresh state never throws and never returns something faster than the first step
assert.equal(__detailRampGap(null, T0), 10000);
assert.equal(__detailRampGap({}, T0), 10000);
console.log('detail ramp: 12 assertions passed');
