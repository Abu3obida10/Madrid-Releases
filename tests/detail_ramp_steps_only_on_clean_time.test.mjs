// The owner's ladder (parent 14:26 Cairo): inside a favourite's live window the detail gap climbs
// 5 s -> 3 s -> 2 s, one step every 20 clean minutes, 2 s is today's ceiling, and one refusal puts it
// back to 60 s for the rest of the window. This measures the rule the payload ships.
import fs from 'node:fs';
import assert from 'node:assert/strict';

const src = fs.readFileSync(new URL('../worker/madrid-live.deployed', import.meta.url), 'utf8');
const m = src.match(/const DETAIL_RAMP_MS=\[[^\]]*\];\nfunction __detailRampGap\(dr,now\)\{[\s\S]*?\n\}\n/);
assert.ok(m, '__detailRampGap must exist in the payload');
const { __detailRampGap, DETAIL_RAMP_MS } = new Function(`${m[0]}; return {__detailRampGap,DETAIL_RAMP_MS};`)();

assert.deepEqual(DETAIL_RAMP_MS, [5000, 3000, 2000], 'the ladder is 5 s, 3 s, 2 s and nothing faster');

const T0 = 1_000_000;
let dr = { step: 0, since: T0, halted: false };
assert.equal(__detailRampGap(dr, T0), 5000, 'step 0 is 5 s, not 60 s');
assert.equal(__detailRampGap(dr, T0 + 19 * 60e3), 5000, '19 clean minutes do not climb');
assert.equal(__detailRampGap(dr, T0 + 20 * 60e3), 3000, '20 clean minutes climb to 3 s');
assert.equal(__detailRampGap(dr, T0 + 39 * 60e3), 3000, 'the next step needs its own 20 minutes');
assert.equal(__detailRampGap(dr, T0 + 40 * 60e3), 2000, '20 more clean minutes climb to 2 s');
assert.equal(__detailRampGap(dr, T0 + 400 * 60e3), 2000, '2 s is the ceiling; it never goes to 1 s');
assert.equal(dr.step, 2);

dr = { step: 0, since: T0, halted: true, halt: { code: 'http 429' } };
assert.equal(__detailRampGap(dr, T0 + 60 * 60e3), 60000, 'a halted ladder is back at 60 s and stays there');
assert.equal(dr.step, 0, 'a halt does not climb');

// fresh state never throws and never returns something faster than the first step
assert.equal(__detailRampGap(null, T0), 5000);
assert.equal(__detailRampGap({}, T0), 5000);
console.log('detail ramp: 12 assertions passed');
