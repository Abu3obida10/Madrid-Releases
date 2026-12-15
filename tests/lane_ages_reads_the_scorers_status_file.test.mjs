// node tests/lane_ages_reads_the_scorers_status_file.test.mjs
// 2026-12-15 (parent 20:50 Cairo). At 18:48Z `lane_ages` reported match_scorers.json LATE 18.7 hours, aged from its
// own generated_utc. That number was the age of the last SUCCESS: runs 81 and 82 had failed since, and the difference
// between "last succeeded" and "last tried" was recorded nowhere the worker reads. A lane can be dead for a day and
// the only number on the row says how long since it worked - never that it stopped trying.
//
// The lane now writes health/match_scorers_status.json on every run, success or not, with last_attempt_utc,
// last_success_utc, ok and reason. This is the same shape news.json already publishes, and the same branch that
// already reads it.
//
// Rules held here:
//   1. match_scorers is aged from the status file, not from the output file's own stamp;
//   2. the attempt and the success are both carried, side by side, so neither can stand in for the other;
//   3. the reason a run failed is on the row, not only in a run summary;
//   4. news.json keeps its own branch - this adds one, it does not replace one.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const path = process.env.PAYLOAD || new URL('../worker/madrid-live.deployed', import.meta.url);
const payload = readFileSync(path, 'utf8');

// the shipped branch, taken whole
const at = payload.indexOf('} else if (name === "match_scorers.json") {');
assert.ok(at > 0, 'the shipped payload has a match_scorers branch in lane_ages');
let depth = 0, end = -1;
for (let k = payload.indexOf('{', at); k < payload.length; k++) {
  if (payload[k] === '{') depth++;
  else if (payload[k] === '}') { depth--; if (depth === 0) { end = k + 1; break; } }
}
const branch = payload.slice(at, end);
assert.ok(branch.length > 200, 'the branch is the whole block, not a stub');

// run it with a stub repo reader that answers the status file
// the branch is written as `} else if (...) {...}` inside the loop; standalone it is an `if`
const standalone = branch.replace(/^\}\s*else if/, 'if');
const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor;
const run = new AsyncFunction('repoFile', 'out', 'name', `
  let stamp = null, field = null, source = "repo", err = null;
  ${standalone}
  return { stamp, field, source, err, out };
`);
const status = {
  last_attempt_utc: '2026-12-15T18:23:41Z',
  last_success_utc: '2026-12-15T00:05:31Z',
  ok: false,
  reason: 'line 41 exited 1',
  step: 'refresh',
};
const res = await run(async () => ({ doc: status }), {}, 'match_scorers.json');

assert.equal(res.stamp, '2026-12-15T00:05:31Z', 'the lane is aged from the last success in the status file');
assert.equal(res.source, 'health', 'and the row says the number came from the health file');
assert.match(res.field, /match_scorers_status\.json last_success_utc/, 'the field names where it was read');

const row = res.out['match_scorers.json:status'];
assert.ok(row, 'the attempt is published beside the success');
assert.equal(row.last_attempt_utc, '2026-12-15T18:23:41Z', 'the last attempt is carried');
assert.equal(row.last_success_utc, '2026-12-15T00:05:31Z', 'the last success is carried');
assert.equal(row.ok, false, 'and whether it worked');
assert.equal(row.reason, 'line 41 exited 1', 'a failed run says why on the row');

// 3. the status file is absent: the row keeps its number, from the output file, and says why it fell back
const repoWithOutput = async (name) => {
  if (name === 'health/match_scorers_status.json') return { error: 'http_404' };
  return { doc: { generated_utc: '2026-12-15T00:05:07Z' } };
};
const res3 = await run(repoWithOutput, {}, 'match_scorers.json');
assert.equal(res3.stamp, '2026-12-15T00:05:07Z',
  'a missing status file does not leave the lane with no stamp - the output file still has one');
assert.equal(res3.source, 'repo', 'and the row says the number came from the repo copy');
assert.match(res3.field, /status file absent/, 'the field says the status file was not there');
const row3 = res3.out['match_scorers.json:status'];
assert.ok(row3, 'the fallback is recorded on the row');
assert.match(row3.reason, /http_404/, 'and the reason names what was missing');
assert.equal(row3.last_success_utc, null, 'no success time is invented');

// 4. the status file has no last_success_utc either: still no blank row
const res3b = await run(async (name) => (name === 'health/match_scorers_status.json'
  ? { doc: { ok: false, last_attempt_utc: '2026-12-15T18:23:41Z' } }
  : { doc: { generated_utc: '2026-12-15T00:05:07Z' } }), {}, 'match_scorers.json');
assert.equal(res3b.stamp, '2026-12-15T00:05:07Z', 'an attempt with no success falls back to the output stamp');

// 5. a failed attempt never becomes the success stamp
const failedOnly = { last_attempt_utc: '2026-12-15T18:23:41Z', ok: false, reason: 'x' };
const res2 = await run(async () => ({ doc: failedOnly }), {}, 'match_scorers.json');
assert.equal(res2.stamp, null, 'an attempt with no success behind it does not become a success stamp');

// the news branch is untouched
assert.ok(payload.includes('field = "health/news_status.json last_success_utc"; source = "health";'),
  'news.json keeps its own branch');

console.log('lane_ages reads the scorers status file, and carries the attempt beside the success');
