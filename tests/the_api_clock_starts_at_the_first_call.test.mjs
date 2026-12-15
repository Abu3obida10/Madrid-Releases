// node tests/the_api_clock_starts_at_the_first_call.test.mjs
// 2026-12-15 (parent 21:17 Cairo). Measured on the served build 19:11Z, /debug printed
//   github_api: since 1970-01-01T00:00:00.000Z, uptime_s 1797362201
// because t0 was Date.now() at isolate load. A diagnosis that lies is worse than no field: 57 years of uptime
// reads as a broken clock, and a reader cannot tell that from a worker that has been up since 1970.
//
// Rules held here:
//   1. before any counted call there is no clock: since and uptime_s are null, not zero and not 1970;
//   2. the clock starts at the first counted call, not when the isolate loaded;
//   3. the call and the 403 are still counted separately.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const path = process.env.PAYLOAD || new URL('../worker/madrid-live.deployed', import.meta.url);
const payload = readFileSync(path, 'utf8');

const at = payload.indexOf('const __GH_API=');
assert.ok(at > 0, 'the shipped payload declares the api clock');
const fnAt = payload.indexOf('function __ghApiReport()', at);
assert.ok(fnAt > at, 'and a report function beside it');
let depth = 0, end = -1;
for (let k = payload.indexOf('{', fnAt); k < payload.length; k++) {
  if (payload[k] === '{') depth++;
  else if (payload[k] === '}') { depth--; if (depth === 0) { end = k + 1; break; } }
}
assert.ok(end > fnAt, 'the report function closes');
const src = payload.slice(at, end);

const api = new Function(`${src}; return { count: __ghApiCount, report: __ghApiReport };`)();

const before = api.report();
assert.equal(before.calls, 0, 'nothing counted yet');
assert.equal(before.since, null, 'no call yet means no clock start - not 1970');
assert.equal(before.uptime_s, null, 'and no uptime to report - not a 57-year figure');
assert.equal(before.calls_per_hour, null, 'no rate over no time');

// the isolate has been "loaded" for over two seconds before the first call; if the clock started at load, the
// uptime below would be 2. It must be 1.
await new Promise((r) => setTimeout(r, 2100));

api.count(200);
const after = api.report();
assert.equal(after.calls, 1, 'the call is counted');
assert.equal(after.r403, 0, 'and it was not a 403');
assert.ok(after.since, 'the first counted call starts the clock');
const sinceMs = Date.parse(after.since);
assert.ok(Number.isFinite(sinceMs), 'since is a real time');
assert.ok(Date.now() - sinceMs < 1500, 'the clock started at the call, not when the isolate loaded');
assert.equal(after.uptime_s, 1, 'uptime is measured from the first call, so two seconds of load are not two seconds of uptime');

api.count(403);
const third = api.report();
assert.equal(third.calls, 2, 'the second call is counted');
assert.equal(third.r403, 1, 'the 403 is counted on its own');
assert.equal(third.since, after.since, 'the clock does not restart on later calls');
