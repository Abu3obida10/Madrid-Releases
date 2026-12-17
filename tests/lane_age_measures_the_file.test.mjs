// node tests/lane_age_measures_the_file.test.mjs
//
// 2026-12-17 (parent 09:34 Cairo): /debug published lane_ages["match_live.json"] as
//   {stamp: null, stamp_field: "newest served row read_at", source: "served", hours: null, max_h: 12,
//    state: "LATE", error: "no_stamp"}
// while the served /match_live.json carried 424 rows, 423 of them with read_at_utc, newest
// 2026-12-16T23:01:11Z. At 8.5 hours against a 12 hour limit that lane is ok. Two things were wrong:
// "cannot measure" was being published as "late", and the probe read st.servedLive - which holds only LIVE/HT
// rows, so an idle night empties it and the lane reported no stamp for a file full of them.
//
// Pinned here, against the shipped payload:
//   1. the newest read_at_utc across the file's rows is the stamp;
//   2. a file with no row stamps falls back to its own last_read_utc;
//   3. a file with neither is UNKNOWN, never LATE;
//   4. a measured lane is ok or LATE by the hours against its limit, and exactly at the limit is late;
//   5. __laneAges reads match_live.json from the file, not from st.servedLive.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const path = process.env.PAYLOAD || new URL('../worker/madrid-live.deployed', import.meta.url);
const payload = readFileSync(path, 'utf8');

function parts(text) {
  const out = [];
  for (const chunk of text.split(/^--[0-9a-f]{20,}\r?\n/m)) {
    if (!chunk.trim()) continue;
    const i = chunk.indexOf('\n\n');
    if (i < 0) continue;
    const m = chunk.slice(0, i).match(/name="([^"]+)"/);
    if (!m || !m[1].endsWith('.js')) continue;
    out.push([m[1], chunk.slice(i + 2).replace(/\n--[0-9a-f]{20,}--[\s\S]*$/, '')]);
  }
  return out;
}

const ps = parts(payload);
const workerSrc = (ps.find(([n]) => n === 'worker.js') || [])[1];
assert.ok(workerSrc, 'the payload carries the worker module');

function block(src, marker) {
  const start = src.indexOf(marker);
  assert.ok(start >= 0, 'the shipped payload has ' + marker);
  let depth = 0, seen = false;
  for (let k = start; k < src.length; k++) {
    if (src[k] === '{') { depth++; seen = true; }
    else if (src[k] === '}') { depth--; if (seen && depth === 0) return src.slice(start, k + 1); }
  }
  throw new Error('unbalanced braces after ' + marker);
}

const newest = new Function('return ' + block(workerSrc, 'function __newestRowRead(doc)'))();
const laneState = new Function('return ' + block(workerSrc, 'function __laneState(stamp,max_h,now)'))();

const NOW = Date.parse('2026-12-17T07:33:00Z');

// 1. the newest row stamp wins, over older rows and over the file's own last_read_utc
{
  const doc = {
    last_read_utc: '2026-12-16T23:01:11Z',
    rows: [
      { match_key: 'a', read_at_utc: '2026-12-05T23:06:52Z' },
      { match_key: 'b', read_at_utc: '2026-12-16T23:01:11Z' },
      { match_key: 'c', read_at_utc: '2026-12-10T18:00:00Z' },
      { match_key: 'd' },
    ],
  };
  assert.equal(newest(doc), '2026-12-16T23:01:11Z', 'the newest stamped row is the stamp');
}

// 2. no row stamps at all falls back to the file's own last_read_utc
{
  assert.equal(newest({ last_read_utc: '2026-12-16T22:16:12Z', rows: [{ match_key: 'a' }, { match_key: 'b' }] }),
    '2026-12-16T22:16:12Z', 'an unstamped file is aged by its own last_read_utc, not left blank');
  assert.equal(newest({ rows: [] }), null, 'an empty file has no stamp');
  assert.equal(newest(null), null, 'a missing document has no stamp');
}

// 3. an unmeasured lane is UNKNOWN, never LATE
{
  const unknown = laneState(null, 12, NOW);
  assert.equal(unknown.state, 'UNKNOWN', 'no stamp means not measured, not late; got ' + JSON.stringify(unknown));
  assert.equal(unknown.hours, null, 'and it publishes no hours rather than a made-up number');
  assert.equal(unknown.error, 'no_stamp', 'and says why');
}

// 4. a measured lane is ok or LATE by the hours, and exactly at the limit is late
{
  const fresh = laneState('2026-12-16T23:01:11Z', 12, NOW);
  assert.equal(fresh.hours, 8.5, 'the 23:01:11Z stamp is 8.5 hours old at 07:33Z');
  assert.equal(fresh.state, 'ok', 'and 8.5 hours against a 12 hour limit is ok, not late; got ' + fresh.state);

  assert.equal(laneState('2026-12-16T19:33:00Z', 12, NOW).state, 'LATE', '13 hours against 12 is late');
  assert.equal(laneState('2026-12-16T19:33:00Z', 12, NOW).hours, 12, 'and the hours are published beside it');
  assert.equal(laneState('2026-12-16T19:33:00Z', 12, NOW).state, 'LATE', 'exactly at the limit is late, not ok');
  assert.equal(laneState('not-a-date', 12, NOW).state, 'UNKNOWN', 'an unparseable stamp is also unmeasured');
}

// 5. the lane reads the file, and no unmeasured branch can emit LATE
{
  const fn = block(workerSrc, 'async function __laneAges(st)');
  const fnCode = fn.replace(/\/\*[\s\S]*?\*\//g, '');
  assert.ok(!/servedLive/.test(fnCode), '__laneAges no longer reads st.servedLive in code - it holds only LIVE/HT rows');
  assert.match(fn, /__newestRowRead\(f\.doc\)/, 'the match_live row stamp comes from the file document');
  assert.match(fn, /__laneState\(stamp, max_h, now\)/, 'the ok/LATE/UNKNOWN decision comes from the one helper');
  assert.ok(!/state: "LATE", error: err \|\| "no_stamp"/.test(fn), 'the unmeasured branch no longer publishes LATE');
  assert.ok(!/isNaN\(at\)\s*\n?\s*\?/.test(fn), 'the old inline isNaN ternary is gone');
  assert.match(fn, /if \(f\.error\) \{ out\[name\] = \{[^}]*state: "UNKNOWN"/, 'a failed file read is UNKNOWN, not LATE');
  assert.match(fn, /catch \(e\) \{ out\[name\] = \{[^}]*state: "UNKNOWN"/, 'a thrown probe is UNKNOWN, not LATE');
}

console.log('lane age measures the file: %d cases pass', 5);
