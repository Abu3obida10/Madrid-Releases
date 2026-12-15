// node tests/a_lane_at_its_limit_is_late.test.mjs
// 2026-12-15 (parent 21:29 Cairo). Measured on /debug at 19:28:31Z:
//   lane_ages.lanes["match_center.json"] = { stamp: "2026-12-15T18:28:40Z", hours: 1, max_h: 1, state: "ok" }
// while the centre had not been written for 3,594 seconds - one minute short of the alert. The comparison was
// `h > max_h`, so a lane sitting exactly on its limit was called fine, in the minute the problem started.
//
// A limit is a limit: at the limit is late. The arithmetic is kept as it was - the age is rounded to a tenth of an
// hour off the row's own stamp - only the comparison changes.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const path = process.env.PAYLOAD || new URL('../worker/madrid-live.deployed', import.meta.url);
const payload = readFileSync(path, 'utf8');

// the shipped expression, run
const marker = 'return { stamp: stamp, stamp_field: field, source: source, hours: h, max_h: max_h, state:';
const at = payload.indexOf(marker);
assert.ok(at > 0, 'the shipped payload builds the lane row');
const open = payload.lastIndexOf('(() => {', at);
assert.ok(open > 0, 'and does it inside the IIFE that rounds the age');
let depth = 0, end = -1;
for (let k = payload.indexOf('{', open); k < payload.length; k++) {
  if (payload[k] === '{') depth++;
  else if (payload[k] === '}') { depth--; if (depth === 0) { end = k + 1; break; } }
}
const iife = payload.slice(open, end) + ')()';
const run = new Function('now', 'at', 'stamp', 'field', 'source', 'max_h',
  'return ' + iife + ';');

const hour = 3600e3;
const now = Date.parse('2026-12-15T19:28:40Z');
const stamp = '2026-12-15T18:28:40Z';

// 1. exactly at the limit is late - the measured case
const onLimit = run(now, Date.parse(stamp), stamp, 'generated_utc', 'repo', 1);
assert.equal(onLimit.hours, 1, 'one hour old');
assert.equal(onLimit.state, 'LATE', 'a lane exactly at its limit is late, not ok');

// 2. over the limit is late
const over = run(now + hour, Date.parse(stamp), stamp, 'generated_utc', 'repo', 1);
assert.equal(over.hours, 2);
assert.equal(over.state, 'LATE');

// 3. under the limit is still ok - the guard must not cry wolf
const under = run(now, Date.parse('2026-12-15T19:20:00Z'), '2026-12-15T19:20:00Z', 'generated_utc', 'repo', 1);
assert.equal(under.hours, 0.1);
assert.equal(under.state, 'ok');

// 4. a fractional limit behaves the same way: 0.25 h is late at 0.3, ok at 0.2
const quarterLate = run(now, Date.parse('2026-12-15T19:12:40Z'), '2026-12-15T19:12:40Z', 'generated_utc', 'repo', 0.25);
assert.equal(quarterLate.state, 'LATE', '0.3 h against a 0.25 h limit is late');
const quarterOk = run(now, Date.parse('2026-12-15T19:20:40Z'), '2026-12-15T19:20:40Z', 'generated_utc', 'repo', 0.25);
assert.equal(quarterOk.state, 'ok', '0.1 h against a 0.25 h limit is ok');

// 5. the old comparison is gone
assert.equal(payload.includes('state: h > max_h'), false, 'the exclusive comparison is gone');

console.log('a lane at its limit is late');
