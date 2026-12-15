// node tests/a_fixture_under_two_kickoffs_is_superseded.test.mjs
// 2026-12-15 (parent 20:29 Cairo). One fixture, two rows. On the served /live_ticks.json at 18:28:43Z:
//   `2026-12-15|17:30|ys:2530|ys:101915`  LIVE,     read 18 s earlier
//   `2026-12-15|17:00|ys:2530|ys:101915`  delayed,  read_at_utc null - never read
// The auditor reading the second row was right about that row and wrong about the match. It was the only duplicated
// fixture in 411 rows, and nothing in the file said which one a reader should draw.
//
// Rules held here:
//   1. rows are never removed from the file - the older kickoff key is marked, not deleted;
//   2. the mark names the key that supersedes it and says why, in words;
//   3. the newest kickoff key wins, and it is not marked;
//   4. a superseded row is not counted as a second live match by the census.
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
  fn('__supersedeDuplicateKickoffs'),
  fn('__liveRowCensus'),
].join('\n');
const { __supersedeDuplicateKickoffs, __liveRowCensus } = new Function(
  shipped + '\nreturn {__supersedeDuplicateKickoffs,__liveRowCensus};')();

const now = Date.parse('2026-12-15T18:30:00.000Z');
const at = (msAgo) => new Date(now - msAgo).toISOString();

// 1. the measured case, exactly as it was served
const ms = {
  '2026-12-15|17:30|ys:2530|ys:101915': { status: 'LIVE', minute: 68, home_goals: 1, away_goals: 0, read_at_utc: at(18e3) },
  '2026-12-15|17:00|ys:2530|ys:101915': { status: 'DELAYED', minute: null, read_at_utc: null },
  '2026-12-15|18:00|ys:4031|ys:8603': { status: 'LIVE', minute: 27, home_goals: 0, away_goals: 0, read_at_utc: at(20e3) },
  '2026-12-15|18:00|ys:189639|ys:9864': { status: 'DELAYED', read_at_utc: null },
};
const before = Object.keys(ms);
const marked = __supersedeDuplicateKickoffs(ms, now);

assert.deepEqual(Object.keys(ms), before, 'no row is removed from the file');
assert.equal(ms['2026-12-15|17:30|ys:2530|ys:101915'].superseded, undefined,
  'the newest kickoff key for the fixture is not marked');
assert.equal(ms['2026-12-15|17:00|ys:2530|ys:101915'].superseded, true,
  'the older kickoff key for the same fixture is marked superseded');
assert.equal(ms['2026-12-15|17:00|ys:2530|ys:101915'].superseded_by, '2026-12-15|17:30|ys:2530|ys:101915',
  'and it names the row a reader should draw instead');
assert.match(ms['2026-12-15|17:00|ys:2530|ys:101915'].superseded_reason, /newer kickoff key/,
  'the reason is written on the row in words');
assert.equal(ms['2026-12-15|17:00|ys:2530|ys:101915'].status, 'DELAYED',
  'the marked row keeps its own status - it is marked, not rewritten');
assert.equal(ms['2026-12-15|18:00|ys:4031|ys:8603'].superseded, undefined,
  'a fixture with one key is untouched');
assert.equal(ms['2026-12-15|18:00|ys:189639|ys:9864'].superseded, undefined,
  'so is a delayed fixture with no duplicate');
assert.deepEqual(marked, [{ key: '2026-12-15|17:00|ys:2530|ys:101915', superseded_by: '2026-12-15|17:30|ys:2530|ys:101915' }],
  'exactly one row is marked, and it is reported by name');

// 2. three keys for one fixture: newest wins, the other two are marked
const three = {
  '2026-12-15|16:30|ys:1|ys:2': { status: 'DELAYED' },
  '2026-12-15|17:30|ys:1|ys:2': { status: 'LIVE', read_at_utc: at(10e3) },
  '2026-12-15|17:00|ys:1|ys:2': { status: 'DELAYED' },
};
__supersedeDuplicateKickoffs(three, now);
assert.equal(three['2026-12-15|17:30|ys:1|ys:2'].superseded, undefined, 'the newest of three wins');
assert.equal(three['2026-12-15|16:30|ys:1|ys:2'].superseded_by, '2026-12-15|17:30|ys:1|ys:2');
assert.equal(three['2026-12-15|17:00|ys:1|ys:2'].superseded_by, '2026-12-15|17:30|ys:1|ys:2');

// 3. running the pass again does not re-mark, so the timestamp on a row is stable
const first = ms['2026-12-15|17:00|ys:2530|ys:101915'].superseded_at;
assert.deepEqual(__supersedeDuplicateKickoffs(ms, now + 60e3), [], 'a second pass marks nothing new');
assert.equal(ms['2026-12-15|17:00|ys:2530|ys:101915'].superseded_at, first,
  'and does not move the timestamp of a row it already marked');

// 4. a superseded row is not a second live match
const dupLive = {
  '2026-12-15|17:30|ys:9|ys:8': { status: 'LIVE', read_at_utc: at(10e3) },
  '2026-12-15|17:00|ys:9|ys:8': { status: 'LIVE', read_at_utc: at(10e3) },
};
assert.equal(__liveRowCensus(dupLive, now).n, 2, 'before the pass, both rows count as live');
__supersedeDuplicateKickoffs(dupLive, now);
assert.equal(__liveRowCensus(dupLive, now).n, 1, 'after it, the fixture counts once');

// 5. the pass runs before the census, and its result is published
const supAt = payload.indexOf('const __sup=__supersedeDuplicateKickoffs(ms,now);');
assert.ok(supAt > 0, 'the tick route runs the pass on the rows it publishes');
assert.ok(supAt < payload.indexOf('this.st.liveCensus=__liveRowCensus(ms,now);'),
  'and runs it before the census counts them');
assert.ok(payload.includes('superseded:(this.st.superseded||null)'),
  'the served document and /debug both publish what was superseded');

console.log('a fixture under two kickoff keys is marked superseded, never removed');
