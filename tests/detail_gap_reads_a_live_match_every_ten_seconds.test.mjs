// The detail pace decides how late a goal can be: a goal comes from the detail read, so the gap between two
// detail reads of the same match is a floor on goal latency. This measures the rule the payload ships.
import fs from 'node:fs';
import assert from 'node:assert/strict';

const src = fs.readFileSync(new URL('../worker/madrid-live.deployed', import.meta.url), 'utf8');
const m = src.match(/function __detailGap\(liveN,favLive\)\{[\s\S]*?\n\}\n/);
assert.ok(m, '__detailGap must exist in the payload');
const __detailGap = new Function(`${m[0]}; return __detailGap;`)();

assert.equal(__detailGap(1, false), 10000, 'one live match is read every 10 s, not every 60 s');
assert.equal(__detailGap(2, false), 20000, 'two live rows share the budget');
assert.equal(__detailGap(6, false), 60000, 'six live rows: 60 s each, same as before');
assert.equal(__detailGap(0, false), 10000, 'no live row: the floor, not a divide by zero');
assert.equal(__detailGap(1, true), 10000, 'a favourite in play is pinned at 10 s');
assert.equal(__detailGap(9, true), 10000, 'a favourite in play stays 10 s whatever else is live');

// the hourly budget the cap enforces: 400 detail reads an hour
for (const n of [1, 2, 3, 6, 12]) {
  const gap = __detailGap(n, false);
  const readsPerHour = Math.round(3600e3 / gap);
  assert.ok(readsPerHour <= 400, `liveN=${n}: ${readsPerHour} reads/hour must stay under the 400 cap`);
}
assert.equal(Math.round(3600e3 / __detailGap(1, false)), 360, 'one live match: 360 reads/hour');
console.log('detail gap: 11 assertions passed');
