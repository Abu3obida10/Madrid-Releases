// The detail pace decides how late a goal can be: a goal comes from the detail read, so the gap between two
// detail reads of the same match is a floor on goal latency. This measures the rule the payload ships.
import fs from 'node:fs';
import assert from 'node:assert/strict';

const src = fs.readFileSync(new URL('../worker/madrid-live.deployed', import.meta.url), 'utf8');
const m = src.match(/function __detailGap\(liveN,favLive\)\{[\s\S]*?\n\}\n/);
assert.ok(m, '__detailGap must exist in the payload');
const __detailGap = new Function(`${m[0]}; return __detailGap;`)();

// the owner's target (15:28 Cairo): under 30 s per row, measured on the served rows
for (const n of [1, 2, 3]) {
  const gap = __detailGap(n, false);
  assert.ok(n > 3 || gap * n <= 30000, `liveN=${n}: ${gap * n} ms per row must stay under 30 s`);
  assert.ok(Math.round(3600e3 / gap) <= 400, `liveN=${n}: ${Math.round(3600e3 / gap)} reads/hour must stay under 400`);
}
// one row is read per cycle, so the per-row interval is the cycle times the live rows - 9N seconds
for (const n of [1, 2, 3, 8]) {
  assert.equal(__detailGap(n, false), 10000, `liveN=${n}: the cycle is 10 s = 360 reads/hour with 40 of margin`);
  assert.equal(__detailGap(n, false) * n, 10000 * n, `liveN=${n}: per-row is 10N seconds`);
}
assert.equal(__detailGap(2, false) * 2, 20000, 'two live rows: 20 s per row, inside the app gate');
assert.equal(__detailGap(3, false) * 3, 30000, 'three live rows: 30 s per row, the edge of the app gate');
assert.equal(__detailGap(8, false) * 8, 80000, 'eight live rows: 80 s per row - the quota, shared equally');
assert.equal(__detailGap(0, false), 10000, 'no live row: the floor, not a divide by zero');
assert.equal(__detailGap(1, true), 10000, 'a favourite in play is pinned at 10 s');
assert.equal(__detailGap(9, true), 10000, 'a favourite in play stays 10 s whatever else is live');

// the hourly budget the cap enforces: 400 detail reads an hour
for (const n of [1, 2, 3, 6, 12]) {
  const gap = __detailGap(n, false);
  const readsPerHour = Math.round(3600e3 / gap);
  assert.ok(readsPerHour <= 400, `liveN=${n}: ${readsPerHour} reads/hour must stay under the 400 cap`);
}
assert.equal(Math.round(3600e3 / __detailGap(1, false)), 360, 'the cycle is 360 reads/hour: 40 under the cap');
console.log('detail gap: per-row under 30 s and under 400 reads/hour up to three rows');
