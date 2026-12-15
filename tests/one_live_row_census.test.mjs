// node tests/one_live_row_census.test.mjs
// 2026-12-15 (parent 20:29 Cairo). One /debug response, at one instant, carried five fields about live rows and three
// different counts: live_n 4, live_freshness.rows_live 10, rows_still_marked_live 4, rows_live_claim_expired 6, and
// in_play 4 on the served document. Each was counted by its own loop with its own filter, and one of them counted the
// worker's internal state under a name that said the published file.
//
// Cause: the word "live" had five counters and no definition. The fix is one function, one census, and every other
// number derived from it - so the numbers cannot disagree, they can only be read.
//
// Rules held here:
//   1. one census function counts live rows, from the rows, never from a counter;
//   2. a row is live when its own status, canonicalised, is LIVE or HT - either spelling of the field, either shape
//      of the row;
//   3. the age comes off the row's own timestamp, and a row with none is counted as never read, not as fresh;
//   4. /debug publishes one reference (the served census) and the rest derived from it; the pace input is published
//      under its own name.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const path = process.env.PAYLOAD || new URL('../worker/madrid-live.deployed', import.meta.url);
const payload = readFileSync(path, 'utf8');

function fn(name) {
  const start = payload.indexOf('function ' + name + '(');
  assert.ok(start >= 0, 'the shipped payload has ' + name);
  let depth = 0;
  for (let k = payload.indexOf('{', start); k < payload.length; k++) {
    if (payload[k] === '{') depth++;
    else if (payload[k] === '}') { depth--; if (depth === 0) return payload.slice(start, k + 1); }
  }
  throw new Error('unbalanced braces in ' + name);
}
function decl(name) {
  const m = payload.match(new RegExp('(?:const|let|var)\\s+' + name + '\\s*=\\s*([^;\\n]+);'));
  assert.ok(m, 'the shipped payload declares ' + name);
  return m[1];
}

const shipped = [
  'const LIVE_WINDOW_MIN=' + decl('LIVE_WINDOW_MIN') + ';',
  'const __STATUS_SET=' + decl('__STATUS_SET') + ';',
  'const __STATUS_ALIAS=' + decl('__STATUS_ALIAS') + ';',
  fn('__normStatus'),
  fn('__rowReadMs'),
  fn('__liveRowCensus'),
].join('\n');
const { __liveRowCensus, __rowReadMs } = new Function(shipped + '\nreturn {__liveRowCensus,__rowReadMs};')();

const now = Date.parse('2026-12-15T18:30:00.000Z');
const at = (msAgo) => new Date(now - msAgo).toISOString();

// 1. a published row (read_at_utc) and a state row (lastSeenAt) are counted the same way
const published = {
  a: { status: 'LIVE', read_at_utc: at(18e3) },
  b: { status: 'live', read_at_utc: at(4 * 60e3) },
  c: { status: 'LIVE', read_at_utc: at(11 * 60e3) },
  d: { status: 'LIVE', read_at_utc: at(90 * 60e3) },
  e: { status: 'FT', read_at_utc: at(6 * 3600e3) },
  f: { status: 'LIVE', read_at_utc: null },
  g: { status: 'DELAYED', read_at_utc: null },
};
const p = __liveRowCensus(published, now);
assert.equal(p.n, 5, 'five rows claim live: three by exact spelling, one lower case, one with no read');
assert.equal(p.read_within_10m, 2, 'two of them were read inside the ten-minute window');
assert.equal(p.read_within_60m, 3, 'three were read inside the hour');
assert.equal(p.claim_expired, 1, 'one was read over an hour ago and still claims live');
assert.equal(p.no_read_at_all, 1, 'one carries no timestamp at all - counted, not treated as fresh');
assert.equal(p.n, p.read_within_60m + p.claim_expired + p.no_read_at_all,
  'the three buckets account for every live row, so none can be lost between them');

// 2. the same census on the worker's own row shape
const state = {
  x: { status365: 'LIVE', lastSeenAt: now - 30e3 },
  y: { status: 'HT', lastSeenAt: now - 20 * 60e3 },
  z: { status365: 'FT', lastSeenAt: now - 6 * 3600e3 },
};
const st = __liveRowCensus(state, now);
assert.equal(st.n, 2, 'the state shape is counted by the same rule');
assert.equal(st.read_within_10m, 1, 'and its age is read off lastSeenAt');
assert.equal(st.read_within_60m, 2);

// 3. a row with no usable timestamp is not fresh
assert.ok(Number.isNaN(__rowReadMs({ status: 'LIVE' })), 'no timestamp reads as NaN, not as zero');
assert.ok(Number.isNaN(__rowReadMs(null)), 'and a missing row does not throw');

// 4. the age is off the row, not off a counter: move the clock, not the row
const moved = __liveRowCensus({ a: { status: 'LIVE', read_at_utc: at(0) } }, now + 11 * 60e3);
assert.equal(moved.read_within_10m, 0, 'eleven minutes later the same read is outside the window');

// 5. one reference on /debug, the rest derived from it
assert.ok(payload.includes('live_rows:{served:(this.st.liveCensus||null),state:(this.st.liveCensusState||null),reference:\'served\''),
  '/debug publishes one reference census, with the state census named separately');
assert.ok(payload.includes('rows_still_marked_live:((this.st.liveCensus)?(this.st.liveCensus.n-this.st.liveCensus.claim_expired):null)'),
  'rows_still_marked_live is derived from the reference');
assert.ok(payload.includes('rows_live_claim_expired:((this.st.liveCensus)?this.st.liveCensus.claim_expired:null)'),
  'rows_live_claim_expired is derived from the reference');
assert.ok(payload.includes('pace_live_n:this.st.liveN??null'),
  'the number the detail pace is set from is published under its own name');
assert.equal(/(^|[^_a-zA-Z])live_n:this\.st\.liveN/m.test(payload), false,
  'live_n is no longer the raw pace counter wearing the name of the live row count');

// 6. the other two counters now read the census instead of counting for themselves
assert.ok(payload.includes('const c=this.st.liveCensus||__liveRowCensus(ms,now)'),
  'the served live_rows object reads the census');
assert.ok(payload.includes('const __lc=(this.st.liveCensus||null); __live=(__lc?__lc.n:null);'),
  'live_freshness.rows_live reads the census, and is null rather than 0 when there is none');
assert.equal(payload.includes('for(const m of Object.values(st.m)){ const s=String((m&&(m.status365||m.status))'),
  false, 'the third loop over the state is gone');

console.log('one census of live rows, and every other number derived from it');
