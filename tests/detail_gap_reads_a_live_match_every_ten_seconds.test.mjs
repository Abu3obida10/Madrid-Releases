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
  assert.ok(gap * n <= 30000, `liveN=${n}: ${gap * n} ms per row must stay under 30 s`);
  assert.ok(Math.round(3600e3 / gap) <= 400, `liveN=${n}: ${Math.round(3600e3 / gap)} reads/hour must stay under 400`);
}
assert.equal(__detailGap(1, false), 27000, 'one live row: 27 s per row');
assert.equal(__detailGap(2, false), 13500, 'two live rows: 13.5 s per cycle, 27 s per row');
assert.equal(__detailGap(3, false), 9000, 'three live rows: 9 s per cycle, 27 s per row, 400 reads/hour');
assert.equal(__detailGap(9, false), 9000, 'past three rows the 400/hour ceiling binds, not the rotation');
assert.equal(__detailGap(0, false), 27000, 'no live row: the one-row interval, not a divide by zero');
assert.equal(__detailGap(1, true), 10000, 'a favourite in play is pinned at 10 s');
assert.equal(__detailGap(9, true), 10000, 'a favourite in play stays 10 s whatever else is live');

// the hourly budget the cap enforces: 400 detail reads an hour
for (const n of [1, 2, 3, 6, 12]) {
  const gap = __detailGap(n, false);
  const readsPerHour = Math.round(3600e3 / gap);
  assert.ok(readsPerHour <= 400, `liveN=${n}: ${readsPerHour} reads/hour must stay under the 400 cap`);
}
assert.equal(Math.round(3600e3 / __detailGap(1, false)), 133, 'one live row: 133 reads/hour, far under the ceiling');
console.log('detail gap: per-row under 30 s and under 400 reads/hour up to three rows');
