// node tests/every_row_says_whether_it_was_read.test.mjs
// 2026-12-15 (parent 21:38 Cairo). Measured on the served /live_ticks.json at 19:38:20.927Z: 1 row of 411 carried
// `read_at_utc: null` - `2026-12-15|18:00|ys:189639|ys:9864`, DELAYED from the schedule, 98 minutes past its kickoff,
// no score, no age. A null field and a null number say "missing", not "nothing has ever read this row", which is the
// fact. The row is an inference with a shelf life and it is dropped at 120 minutes, but until then it reads as a row
// that is merely quiet.
//
// Rules held here:
//   1. every published row carries one field, `read_state`, from a closed set of three;
//   2. the value comes off the row's own timestamp, never off a counter;
//   3. `never_read` is its own word - it is not a zero age and not a missing field;
//   4. the counts are published, so a document with a row nobody read says how many.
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
  fn('__keepLastRead'),
  fn('__normStatus'),
  fn('__normaliseStatuses'),
].join('\n');
const { __normaliseStatuses } = new Function(shipped + '\nreturn {__normaliseStatuses};')();

const now = Date.parse('2026-12-15T19:38:20.927Z');
const at = (msAgo) => new Date(now - msAgo).toISOString();
const ms = {
  // the measured row: built from the schedule, never read
  '2026-12-15|18:00|ys:189639|ys:9864': { status: 'DELAYED', status_source: 'schedule', read_at_utc: null, minute: null, home_goals: null, away_goals: null },
  'live-read-now': { status: 'LIVE', read_at_utc: at(18e3) },
  'live-read-old': { status: 'LIVE', read_at_utc: at(11 * 60e3) },
  'finished-with-read': { status: 'FT', read_at_utc: at(40 * 60e3) },
  'finished-no-read': { status: 'FT', read_at_utc: null },
};
__normaliseStatuses(ms, now);

assert.equal(ms['2026-12-15|18:00|ys:189639|ys:9864'].read_state, 'never_read',
  'the row nobody read says so, in its own word');
assert.equal(ms['live-read-now'].read_state, 'read');
assert.equal(ms['live-read-old'].read_state, 'read_stale', 'a read past the window is stale, not absent');
assert.equal(ms['finished-with-read'].read_state, 'read',
  'a finished row with an old read is read, not stale - it claims nothing current');
assert.equal(ms['finished-no-read'].read_state, 'never_read', 'and a finished row with no read says that too');

// every row gets one of exactly three values - no row is left without the field
const allowed = new Set(['read', 'read_stale', 'never_read']);
for (const [k, r] of Object.entries(ms)) {
  assert.ok(allowed.has(r.read_state), 'row ' + k + ' has a read_state from the closed set: ' + r.read_state);
}

// the value is off the row's timestamp: move the clock, not the row
const moved = { r: { status: 'LIVE', read_at_utc: at(0) } };
__normaliseStatuses(moved, now + 11 * 60e3);
assert.equal(moved.r.read_state, 'read_stale', 'eleven minutes later the same read is stale');

// the counts are published, and they are counted on the published rows
assert.ok(payload.includes("const __rs={read:0,read_stale:0,never_read:0}"), 'the pass counts the three states');
assert.ok(payload.includes('read_states:(this.st.readStates||null)'), 'the served document publishes the counts');
assert.ok(payload.includes('read_states:this.st.readStates||null'), '/debug publishes them too');

console.log('every published row says whether it was read');
