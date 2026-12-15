// node tests/the_live_count_reads_the_clock_the_row_has.test.mjs
// 2026-12-15 (parent 14:26 Cairo): the served /match_live.json carried a row with `status: "live"`, score 0-0,
// minute 5' - and the same document said `live_rows: 0` and `no_live_matches: true` at its top level, with that
// row's `availability` still reading {state:"upcoming", ar:"لسه ما بدأتش"}. Measured on Albukiryah x Jeddah
// (2026-12-15|12:20|ys:1017726|ys:1017737) at 12:25Z.
//
// The cause is one clock read from the wrong field. Rows the worker overlays onto the published base keep the
// base's `read_at_utc` (null - the base row was built by the lane, which stamps `last_read_at`, not this) and the
// tick's own read time lands in `ticks_read_at_utc`. `__liveRows` read `read_at_utc` only, so it counted zero,
// `no_live_matches` came out true, and `availability` was never recomputed on the overlaid row at all.
//
// A document that says "live" in a row and "nothing is live" at the top is worse than a document that is merely
// incomplete: a reader that trusts the summary stops looking at the row. So the count and the availability are
// held to ONE clock, read from the row by one function, and this test runs that function out of the payload that
// ships rather than a copy of it.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const payload = readFileSync(new URL('../worker/madrid-live.deployed', import.meta.url), 'utf8');

function extract(name) {
  const i = payload.indexOf('function ' + name + '(');
  assert.ok(i >= 0, 'the shipped payload has ' + name);
  // brace-match the function body so the test runs the shipped source, not a regex fragment of it
  let depth = 0, j = payload.indexOf('{', i);
  for (let k = j; k < payload.length; k++) {
    if (payload[k] === '{') depth++;
    else if (payload[k] === '}') { depth--; if (depth === 0) return payload.slice(i, k + 1); }
  }
  throw new Error('unbalanced braces in ' + name);
}

const src = extract('__rowReadClock') + '\n' + extract('__liveCount') + '\nreturn {__rowReadClock, __liveCount};';
const { __rowReadClock, __liveCount } = new Function(src)();

const NOW = Date.parse('2026-12-15T12:25:00.000Z');
const ago = (s) => new Date(NOW - s * 1000).toISOString();

// 1. the exact row the served document carried: live, base read_at_utc null, tick stamp 4 s old
const live = { match_key: '2026-12-15|12:20|ys:1017726|ys:1017737', status: 'live', read_at_utc: null, ticks_read_at_utc: ago(4) };
assert.equal(__rowReadClock(live), NOW - 4000, 'the row clock falls back to the tick stamp');
assert.equal(__liveCount([live], NOW), 1, 'a live row with only a tick stamp is counted');
assert.equal(__liveCount([live], NOW) === 0, false, 'so no_live_matches cannot come out true on it');

// 2. the base stamp wins when it is there - one clock, the row's own first
assert.equal(__rowReadClock({ read_at_utc: ago(10), ticks_read_at_utc: ago(600) }), NOW - 10000, 'read_at_utc wins over the tick stamp');

// 3. the 60 minute window still decides, whichever field supplied the clock
assert.equal(__liveCount([{ status: 'LIVE', ticks_read_at_utc: ago(59 * 60) }], NOW), 1, '59 min is inside the window');
assert.equal(__liveCount([{ status: 'LIVE', ticks_read_at_utc: ago(61 * 60) }], NOW), 0, '61 min is outside it');
assert.equal(__liveCount([{ status: 'HT', read_at_utc: ago(30) }], NOW), 1, 'HT counts like LIVE');
assert.equal(__liveCount([{ status: 'finished', read_at_utc: ago(30) }], NOW), 0, 'a finished row is not live');
assert.equal(__liveCount([{ status: 'live' }], NOW), 0, 'no clock at all is not a live count');

// 4. the overlaid row must carry the tick stamp and an availability computed from it, not the base's "upcoming"
const branch = payload.slice(payload.indexOf("score_source:t.score_source||null,score_state:(t.score_state||null)"));
assert.ok(/ticks_read_at_utc:\s*t\.read_at_utc\|\|null/.test(payload), 'the overlay carries the tick read stamp');
assert.ok(/availability:availabilityOf\(/.test(payload), 'the overlay recomputes availability from a read clock');

// 5. and the two callers read the same clock: the count uses __liveCount, not a private copy
assert.ok(/const __liveRows=__liveCount\(rows,now\);/.test(payload), 'live_rows comes from __liveCount');

console.log('live count: 12 assertions passed');
